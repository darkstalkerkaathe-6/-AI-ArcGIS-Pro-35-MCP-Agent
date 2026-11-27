using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using Assembly = System.Reflection.Assembly;
using ArcGIS.Core.CIM;
using ArcGIS.Core.Geometry;
using ArcGIS.Desktop.Core;
using ArcGIS.Desktop.Core.Geoprocessing;
using ArcGIS.Desktop.Framework;
using ArcGIS.Desktop.Layouts;
using ArcGIS.Desktop.Framework.Contracts;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Mapping;

namespace Codex.ProLive;

internal class BridgeModule : Module
{
    protected override bool Initialize() { NativeBridge.Start(); return true; }
    protected override void Uninitialize() { NativeBridge.Stop(); }
    protected override bool CanUnload() => true;
}

internal class ToggleBridgeButton : Button
{
    protected override void OnClick()
    {
        NativeBridge.Start();
        TaskProgress.Show();
    }
}

internal static class NativeBridge
{
    internal static readonly string PipeName = "pro-live-" + Environment.ProcessId;
    static readonly string Folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ProLiveBridge");
    static readonly string Descriptor = Path.Combine(Folder, "sessions", Environment.ProcessId + ".json");
    static CancellationTokenSource? lifetime;
    static Task? server;
    static long completed;
    static long drawStarted, drawCompleted, drawStartMs, drawCompleteMs;
    static bool drawEventsSubscribed;

    internal static void Start()
    {
        if (server is { IsCompleted: false }) return;
        if (!drawEventsSubscribed)
        {
            ArcGIS.Desktop.Mapping.Events.DrawStartedEvent.Subscribe(_ => { Interlocked.Increment(ref drawStarted); Interlocked.Exchange(ref drawStartMs,DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()); });
            ArcGIS.Desktop.Mapping.Events.DrawCompleteEvent.Subscribe(_ => { Interlocked.Increment(ref drawCompleted); Interlocked.Exchange(ref drawCompleteMs,DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()); });
            drawEventsSubscribed=true;
        }
        Directory.CreateDirectory(Path.GetDirectoryName(Descriptor)!);
        lifetime = new CancellationTokenSource();
        server = Task.Run(() => Serve(lifetime.Token));
    }

    internal static void Stop()
    {
        lifetime?.Cancel();
        try { File.Delete(Descriptor); } catch (IOException) { }
    }

    static void Log(string text)
    {
        try { File.AppendAllText(Path.Combine(Folder, "bridge.log"), DateTime.UtcNow.ToString("O") + " " + text + "\n"); }
        catch (IOException) { }
    }

    // Requests that only read state may run while a long change (e.g. a GP step) is executing;
    // everything else is serialized, exactly as when the pipe accepted one client at a time.
    static readonly HashSet<string> ReadOnlyOps = new() { "status", "progress", "draw_state", "inventory", "clients", "bye", "window_snapshot" };
    static readonly SemaphoreSlim Changes = new(1, 1);

    static async Task Serve(CancellationToken token)
    {
        Log("Starting " + PipeName);
        bool published = false;
        try
        {
            while (!token.IsCancellationRequested)
            {
                NamedPipeServerStream pipe;
                try
                {
                    // Several instances: a new client can always connect, even while another request runs.
                    // CurrentUserOnly restricts the pipe to this signed-in Windows user.
                    pipe = new NamedPipeServerStream(PipeName, PipeDirection.InOut, NamedPipeServerStream.MaxAllowedServerInstances,
                        PipeTransmissionMode.Byte, PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                    // A transient failure must not end the bridge for the rest of the Pro session.
                    Log("Pipe instance not created, retrying: " + ex.Message);
                    await Task.Delay(1000, token);
                    continue;
                }
                if (!published)
                {
                    var descriptorTemp = Descriptor + ".tmp";
                    File.WriteAllText(descriptorTemp, JsonSerializer.Serialize(new {
                        pid = Environment.ProcessId, pipe = PipeName, version = TaskProgress.Version,
                        target_pro = "3.6", started_utc = Process.GetCurrentProcess().StartTime.ToUniversalTime().ToString("O")
                    }));
                    File.Move(descriptorTemp, Descriptor, true);
                    published = true;
                }
                try { await pipe.WaitForConnectionAsync(token); }
                catch { await pipe.DisposeAsync(); throw; }
                _ = Task.Run(() => Handle(pipe, token));
            }
        }
        catch (OperationCanceledException) { }
        catch (Exception ex) { Log("Server stopped: " + ex); }
        finally { try { File.Delete(Descriptor); } catch (IOException) { } }
    }

    internal static string? ClientOf(JsonElement req) =>
        req.TryGetProperty("client", out var c) && c.ValueKind == JsonValueKind.String ? c.GetString() : null;

    static async Task Handle(NamedPipeServerStream pipe, CancellationToken token)
    {
        await using (pipe)
        {
            string? client = null;
            try
            {
                using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token);
                deadline.CancelAfter(TimeSpan.FromSeconds(20));
                using var reader = new StreamReader(pipe, new UTF8Encoding(false), false, 4096, true);
                var line = await reader.ReadLineAsync(deadline.Token);
                if (line is null || line.Length > 65536) throw new ArgumentException("Invalid request size.");
                using var doc = JsonDocument.Parse(line);
                var req = doc.RootElement.Clone();
                var op = req.GetProperty("op").GetString() ?? "";
                var readOnly = ReadOnlyOps.Contains(op);
                client = Clients.Name(ClientOf(req));
                // Status polling keeps an AI connected but is not one of its commands.
                var command = !readOnly || (op == "progress" && req.TryGetProperty("action", out var a) && a.GetString() == "begin");
                if (Clients.Seen(client, op, command))
                {
                    Log("AI connected: " + client);
                    var joined = client;
                    _ = FrameworkApplication.Current.Dispatcher.InvokeAsync(() => { TaskProgress.Log("AI >> " + joined + " 已连接"); TaskProgress.Refresh(); });
                }
                if (!readOnly) await Changes.WaitAsync(token);
                object result;
                // Dispatch re-checks the request expiry, so a change that waited too long never starts late.
                try { result = await Dispatch(req); }
                finally { if (!readOnly) Changes.Release(); }
                if (op == "progress" && req.TryGetProperty("message", out var said) && said.ValueKind == JsonValueKind.String) Clients.Step(client, said.GetString() ?? "");
                else if (command && op is not ("python" or "progress")) Clients.Step(client, op);
                using var writer = new StreamWriter(pipe, new UTF8Encoding(false), 4096, true) { AutoFlush = true };
                await writer.WriteLineAsync(JsonSerializer.Serialize(new { ok = true, result }));
                Interlocked.Increment(ref completed);
            }
            catch (Exception ex)
            {
                Clients.CountFailure();
                Log((client == null ? "" : "[" + client + "] ") + ex);
                if (pipe.IsConnected)
                {
                    try {
                        using var writer = new StreamWriter(pipe, new UTF8Encoding(false), 4096, true) { AutoFlush = true };
                        await writer.WriteLineAsync(JsonSerializer.Serialize(new { ok = false, error = ex.Message, kind = ex.GetType().Name }));
                    } catch (IOException) { }
                }
            }
        }
    }

    static void CheckDeadline(JsonElement req)
    {
        var expires = req.GetProperty("expires_utc_ms").GetInt64();
        if (DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() > expires)
            throw new TimeoutException("Request expired before execution; no operation was started.");
    }

    static Layer FindLayer(Map map, JsonElement req)
    {
        var uri = req.GetProperty("layer_uri").GetString();
        return map.GetLayersAsFlattenedList().SingleOrDefault(l => l.URI == uri)
            ?? throw new ArgumentException("Layer URI not found in the active map. Refresh pro_status.");
    }

    static double[] FrameBounds(MapFrame frame)
    {
        var e=frame.GetViewExtent();return new[]{e.XMin,e.YMin,e.XMax,e.YMax};
    }
    static object LayerInfo(Layer l)
    {
        string? color = null;
        if (l is FeatureLayer fl && fl.GetRenderer() is CIMSimpleRenderer sr)
            color = sr.Symbol.Symbol.GetColor()?.ToJson();
        return new { name = l.Name, uri = l.URI, visible = l.IsVisible,
            feature_layer = l is FeatureLayer, simple_symbol_color = color };
    }

    static async Task<object> Dispatch(JsonElement req)
    {
        CheckDeadline(req);
        var op = req.GetProperty("op").GetString();
        if (op == "clients") return Clients.Snapshot();
        if (op == "bye")
        {
            var leaving = Clients.Name(ClientOf(req));
            Clients.Bye(leaving); Log("AI disconnected: " + leaving);
            return await FrameworkApplication.Current.Dispatcher.InvokeAsync<object>(() => { TaskProgress.Log("AI >> " + leaving + " 已断开"); TaskProgress.Refresh(); return new { bye = leaving }; });
        }
        if (op == "window_snapshot") return await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => { TaskProgress.Show(); return TaskProgress.Snapshot(req.GetProperty("path").GetString()!); });
        if (op == "progress") return await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => { CheckDeadline(req); return TaskProgress.Apply(req); });
        if (op == "draw_state") return await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => new {
            started=Interlocked.Read(ref drawStarted), completed=Interlocked.Read(ref drawCompleted),
            last_started_ms=Interlocked.Read(ref drawStartMs), last_completed_ms=Interlocked.Read(ref drawCompleteMs),
            active_pane=FrameworkApplication.Panes.ActivePane?.Caption,
            map_ready=MapView.Active?.IsReady, layout_ready=LayoutView.Active?.IsReady
        });
        if (op is not ("status" or "python"))
            await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => { TaskProgress.Log("SDK >> " + op); TaskProgress.Refresh(); });
        if (op == "open_map")
        {
            var map = await QueuedTask.Run(() => {
                CheckDeadline(req);
                return Project.Current.GetItems<MapProjectItem>().Single(x => x.GetMap().URI == req.GetProperty("map_uri").GetString()).GetMap();
            });
            // Reuse an existing view of this map; creating a pane per call piled up duplicate tabs.
            var reused = await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => {
                var pane = FrameworkApplication.Panes.OfType<IMapPane>().FirstOrDefault(p => p.MapView?.Map?.URI == map.URI) as Pane;
                pane?.Activate();
                return pane != null;
            });
            if (!reused) await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => ProApp.Panes.CreateMapPaneAsync(map)).Task.Unwrap();
            return await QueuedTask.Run<object>(() => new { opened = map.Name, reused });
        }
        if (op == "zoom_extent")
        {
            var target = await QueuedTask.Run(() => {
                CheckDeadline(req);
                var view=MapView.Active ?? throw new InvalidOperationException("Open a map view first.");
                var e=req.GetProperty("extent").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                if (e.Length!=4 || e.Any(x=>!double.IsFinite(x)) || e[2]<=e[0] || e[3]<=e[1]) throw new ArgumentException("Use finite xmin,ymin,xmax,ymax in active map CRS.");
                return (view,extent:EnvelopeBuilderEx.CreateEnvelope(e[0],e[1],e[2],e[3],view.Map.SpatialReference));
            });
            var done=await target.view.ZoomToAsync(target.extent,TimeSpan.FromMilliseconds(400));
            return new { zoom_completed=done };
        }
        if (op == "python") return await ExecutePython(req);
        if (op == "add_layer") return await QueuedTask.Run<object>(() => AddLayer(req));
        if (op == "open_project")
        {
            var path = Path.GetFullPath(req.GetProperty("path").GetString()!);
            if (!File.Exists(path) || !path.EndsWith(".aprx", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("An existing .aprx path is required.");
            var opened = await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => Project.OpenAsync(path)).Task.Unwrap();
            return new { opened = opened is not null, path = opened?.URI };
        }
        if (op == "save_project")
        {
            var saved = await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => Project.Current.SaveAsync()).Task.Unwrap();
            return new { saved };
        }
        if (op == "open_layout")
        {
            var name = req.GetProperty("name").GetString();
            var layout = await QueuedTask.Run(() => {
                CheckDeadline(req);
                var items = Project.Current.GetItems<LayoutProjectItem>().Where(x => x.Name == name).ToArray();
                if (items.Length != 1) throw new ArgumentException("Layout name must match exactly one layout.");
                return items[0].GetLayout();
            });
            await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => ProApp.Panes.CreateLayoutPaneAsync(layout)).Task.Unwrap();
            return new { opened = name };
        }
        if (op == "zoom")
        {
            var target = await QueuedTask.Run(() => {
                CheckDeadline(req);
                var view = MapView.Active ?? throw new InvalidOperationException("Open a map view first.");
                return (view, layer: FindLayer(view.Map, req));
            });
            // Native async navigation yields to Pro rather than blocking the Python window.
            bool done = await target.view.ZoomToAsync(target.layer, false, TimeSpan.FromMilliseconds(300));
            if (!done) throw new InvalidOperationException("Navigation was interrupted; inspect the map before retrying.");
            return await QueuedTask.Run<object>(() => new { zoom_completed = done, scale = target.view.Camera.Scale });
        }
        return await QueuedTask.Run<object>(() =>
        {
            CheckDeadline(req);
            var view = MapView.Active;
            if (op=="inventory") return new {
                maps=Project.Current.GetItems<MapProjectItem>().Select(item=>item.GetMap()).Select(m=>new {name=m.Name,uri=m.URI,layers=m.GetLayersAsFlattenedList().Select(LayerInfo).ToArray()}).ToArray(),
                layouts=Project.Current.GetItems<LayoutProjectItem>().Select(item=>item.GetLayout()).Select(l=>new {name=l.Name,width=l.GetPage().Width,height=l.GetPage().Height,
                    elements=l.GetElementsAsFlattenedList().Select(e=>new {name=e.Name,type=e.GetType().Name,text=(e.GetDefinition() as CIMGraphicElement)?.Graphic is CIMTextGraphic t?t.Text:null}).ToArray()}).ToArray()
            };
            if (op == "layout_create")
            {
                var name=req.GetProperty("name").GetString()!;
                if (Project.Current.GetItems<LayoutProjectItem>().Any(x=>x.Name==name)) throw new ArgumentException("Layout already exists; choose a new name.");
                var w=req.GetProperty("width_mm").GetDouble();var h=req.GetProperty("height_mm").GetDouble();
                if (!(w>0&&w<2000&&h>0&&h<2000)) throw new ArgumentException("Invalid page dimensions.");
                var fresh=LayoutFactory.Instance.CreateLayout(w,h,LinearUnit.Millimeters);fresh.SetName(name);
                return new {created=name,elements=fresh.GetElements().Count};
            }
            if (op is "layout_element" or "layout_inspect")
            {
                var layoutName=req.GetProperty("layout_name").GetString()!;
                var layout=Project.Current.GetItems<LayoutProjectItem>().Single(x=>x.Name==layoutName).GetLayout();
                if (op=="layout_inspect") return new {name=layout.Name,elements=layout.GetElementsAsFlattenedList().Select(e=>new {name=e.Name,type=e.GetType().Name,visible=e.GetDefinition().Visible,map_uri=(e as MapFrame)?.Map?.URI,extent=e is MapFrame mf ? FrameBounds(mf) : null}).ToArray()};
                var file=Path.GetFullPath(req.GetProperty("definition_path").GetString()!);
                if (!File.Exists(file)||new FileInfo(file).Length>2000000) throw new ArgumentException("A bounded local CIM element JSON file is required.");
                var json=File.ReadAllText(file);using var parsed=JsonDocument.Parse(json);
                var kind=parsed.RootElement.GetProperty("type").GetString()!;
                var allowed=new[]{"CIMGraphicElement","CIMMapFrame","CIMMarkerNorthArrow","CIMScaleBar","CIMDoubleFillScaleBar","CIMGroupElement","CIMLegend"};
                if (!allowed.Contains(kind)) throw new ArgumentException("Unsupported layout element type.");
                var type=typeof(CIMElement).Assembly.GetType("ArcGIS.Core.CIM."+kind)!;
                var parser=type.GetMethods(System.Reflection.BindingFlags.Public|System.Reflection.BindingFlags.Static).Single(m=>m.Name=="FromJson");
                var definition=(CIMElement)parser.Invoke(null,new object?[]{json,null})!;
                double[]? bounds=null;
                if(req.TryGetProperty("extent",out var extentValue))
                {
                    bounds=extentValue.EnumerateArray().Select(x=>x.GetDouble()).ToArray();
                    if(definition is not CIMMapFrame || bounds.Length!=4 || bounds.Any(x=>!double.IsFinite(x)) || bounds[2]<=bounds[0] || bounds[3]<=bounds[1]) throw new ArgumentException("A map frame extent requires finite xmin,ymin,xmax,ymax in map coordinates.");
                }
                if (definition is CIMMapFrame frame && req.TryGetProperty("map_uri",out var mapUri))
                {
                    var uri=mapUri.GetString();
                    if (!Project.Current.GetItems<MapProjectItem>().Any(m=>m.GetMap().URI==uri)) throw new ArgumentException("Target map not found.");
                    frame.URI=uri;
                    frame.View.ViewableObjectPath=uri;
                }
                var existing=layout.FindElement(definition.Name);
                var update=req.TryGetProperty("update",out var change)&&change.GetBoolean();
                if (update)
                {
                    if (existing==null) throw new ArgumentException("Cannot update a missing element.");
                    existing.SetDefinition(definition);
                    if(bounds!=null && existing is MapFrame ef) ef.SetCamera(EnvelopeBuilderEx.CreateEnvelope(bounds[0],bounds[1],bounds[2],bounds[3],ef.Map.SpatialReference));
                    return new {name=existing.Name,created=false,updated=true};
                }
                if (existing!=null) throw new ArgumentException("Element already exists; inspect before retrying.");
                var element=ElementFactory.Instance.CreateElement(layout,definition);
                if(bounds!=null && element is MapFrame nf) nf.SetCamera(EnvelopeBuilderEx.CreateEnvelope(bounds[0],bounds[1],bounds[2],bounds[3],nf.Map.SpatialReference));
                return new {name=element.Name,created=true,updated=false};
            }
            if (op == "service_credits")
            {
                var name=req.GetProperty("layout_name").GetString();
                var layout=Project.Current.GetItems<LayoutProjectItem>().Single(x=>x.Name==name).GetLayout();
                var text=layout.FindElement("Service_Layer_Credits_Off_Page") as TextElement;
                var created=text==null;
                if (text==null)
                {
                    var symbol=SymbolFactory.Instance.ConstructTextSymbol(ColorFactory.Instance.BlackRGB,20,"Times New Roman","Regular");
                    var point=MapPointBuilderEx.CreateMapPoint(layout.GetPage().Width+10,layout.GetPage().Height-17);
                    text=(TextElement)ElementFactory.Instance.CreateTextGraphicElement(layout,TextType.PointText,point,symbol,
                        "<dyn type=\"layout\" name=\""+name+"\" property=\"serviceLayerCredits\"/>","Service_Layer_Credits_Off_Page",false);
                }
                return new { created, name=text.Name, text=((CIMTextGraphic)text.GetGraphic()).Text,
                    x=text.GetX(),y=text.GetY(),page_width=layout.GetPage().Width,outside_page=text.GetX()>layout.GetPage().Width };
            }
            if (op == "status")
            {
                return new {
                    bridge_version = TaskProgress.Version, pro_version = FileVersionInfo.GetVersionInfo(Environment.ProcessPath!).ProductVersion,
                    pid = Environment.ProcessId, project = Project.Current?.URI,
                    active_map = view?.Map?.Name, map_uri = view?.Map?.URI,
                    scale = view?.Camera?.Scale, completed_requests = Interlocked.Read(ref completed),
                    layers = view?.Map?.GetLayersAsFlattenedList().Select(LayerInfo).ToArray() ?? Array.Empty<object>(),
                    layouts = Project.Current?.GetItems<LayoutProjectItem>().Select(x => (object)new { name = x.Name, path = x.Path }).ToArray() ?? Array.Empty<object>(),
                    capabilities = new[] { "status", "add_layer", "visibility", "color", "zoom", "zoom_extent", "redraw", "python", "open_layout", "open_map", "open_project", "save_project", "progress", "service_credits", "layout_create", "layout_element", "layout_inspect", "draw_state", "inventory" }
                };
            }
            if (view == null) throw new InvalidOperationException("Open a map view first.");
            if (op == "redraw") { view.Redraw(true); return new { redraw_requested = true }; }
            var layer = FindLayer(view.Map, req);
            if (op == "visibility")
            {
                layer.SetVisibility(req.GetProperty("visible").GetBoolean());
                return LayerInfo(layer);
            }
            if (op == "color")
            {
                if (layer is not FeatureLayer fl || fl.GetRenderer() is not CIMSimpleRenderer renderer)
                    throw new ArgumentException("Color editing currently supports simple feature-layer renderers only; existing classifications are preserved.");
                var rgba = req.GetProperty("rgba").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                if (rgba.Length != 4 || rgba.Any(x => !double.IsFinite(x)) || rgba.Take(3).Any(x => x < 0 || x > 255) || rgba[3] < 0 || rgba[3] > 100)
                    throw new ArgumentException("RGBA needs RGB 0..255 and alpha 0..100.");
                renderer.Symbol.Symbol.SetColor(ColorFactory.Instance.CreateRGBColor(rgba[0], rgba[1], rgba[2], rgba[3]));
                fl.SetRenderer(renderer);
                return LayerInfo(layer);
            }
            throw new ArgumentException("Unsupported operation: " + op);
        });
    }

    static string? SourcePath(Layer layer)
    {
        try { var uri = layer.GetPath(); return uri is { IsFile: true } ? Path.GetFullPath(uri.LocalPath) : uri?.ToString(); }
        catch (Exception) { return null; }
    }

    // Layers are created with the SDK on the CIM thread, never by ArcPy inside a GP tool:
    // adding rasters from a running GP tool intermittently broke the GP host (ArgumentNullException, then a crash).
    static object AddLayer(JsonElement req)
    {
        CheckDeadline(req);
        var uri = req.GetProperty("map_uri").GetString();
        var map = Project.Current.GetItems<MapProjectItem>().Select(i => i.GetMap()).SingleOrDefault(m => m.URI == uri)
            ?? throw new ArgumentException("Target map not found: " + uri);
        var path = Path.GetFullPath(req.GetProperty("path").GetString()!);
        var isLayerFile = path.EndsWith(".lyrx", StringComparison.OrdinalIgnoreCase);
        if (!File.Exists(path) && !Directory.Exists(path) && !Directory.Exists(Path.GetDirectoryName(path)))
            throw new ArgumentException("Data source not found: " + path);
        var name = req.TryGetProperty("name", out var n) ? n.GetString() : null;
        var bottom = req.TryGetProperty("position", out var p) && p.GetString() == "bottom";
        var layers = map.GetLayersAsFlattenedList();
        var existing = isLayerFile
            ? layers.FirstOrDefault(l => l.Name == Path.GetFileNameWithoutExtension(path))
            : layers.FirstOrDefault(l => string.Equals(SourcePath(l), path, StringComparison.OrdinalIgnoreCase));
        var layer = existing ?? LayerFactory.Instance.CreateLayer(new Uri(path), map, bottom ? map.Layers.Count : 0, isLayerFile ? null : name);
        if (layer == null) throw new InvalidOperationException("Pro could not create a layer for " + path);
        if (existing != null && !string.IsNullOrEmpty(name) && !isLayerFile) layer.SetName(name);
        if (!layer.IsVisible) layer.SetVisibility(true);
        if (req.TryGetProperty("transparency", out var t)) layer.SetTransparency(t.GetDouble());
        // Keep a named outline (e.g. the study boundary) above rasters added after it.
        if (!bottom && req.TryGetProperty("keep_on_top", out var top) && top.GetString() is { Length: > 0 } topName)
        {
            var outline = map.Layers.FirstOrDefault(l => l.Name == topName && l.URI != layer.URI);
            if (outline != null) map.MoveLayer(outline, 0);
        }
        return new { layer_uri = layer.URI, name = layer.Name, created = existing == null, map_uri = map.URI, path };
    }

    static async Task<object> ExecutePython(JsonElement req)
    {
        CheckDeadline(req);
        var code = req.GetProperty("code").GetString() ?? "";
        if (code.Length > 50000) throw new ArgumentException("Keep each Python operation below 50,000 characters.");
        var jobs = Path.Combine(Folder, "jobs");
        Directory.CreateDirectory(jobs);
        var job = Path.Combine(jobs, Guid.NewGuid().ToString("N") + ".json");
        var output = job + ".result.json";
        var trace = job + ".trace.log";
        await File.WriteAllTextAsync(job, JsonSerializer.Serialize(new { code, output, trace }));
        await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => TaskProgress.BeginTrace(trace));
        try
        {
            var runner = Path.Combine(Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location)!, "Runner", "ProLiveRunner.pyt");
            IGPResult? result = null;
            try {
                result = await Geoprocessing.ExecuteToolAsync(runner + "\\Execute", Geoprocessing.MakeValueArray(job),
                    null, null, null, GPExecuteToolFlags.None);
            }
            catch (Exception ex) when (File.Exists(output)) {
                // The runner's persisted result is authoritative; never execute again.
                // Validate it below, including failed ArcPy results. Keep full host diagnostics.
                Log("GP host exception after runner result: " + job + "\n" + ex);
            }
            if (!File.Exists(output))
                throw new InvalidOperationException("Python runner produced no result: " + string.Join("; ", result?.Messages.Select(x => x.Text) ?? Array.Empty<string>()));
            using var document = JsonDocument.Parse(await File.ReadAllTextAsync(output));
            var payload = document.RootElement;
            if (!payload.GetProperty("ok").GetBoolean())
                throw new InvalidOperationException(payload.GetProperty("error").GetString() + "\n" + payload.GetProperty("traceback").GetString());
            return payload.Clone();
        }
        finally
        {
            try { await FrameworkApplication.Current.Dispatcher.InvokeAsync(() => TaskProgress.EndTrace()); }
            catch (Exception ex) { Log("Nonfatal progress cleanup exception: " + job + "\n" + ex); }
            // Preserve job/result/trace for reconciliation and support; no uncertain replay.
        }
    }
}
