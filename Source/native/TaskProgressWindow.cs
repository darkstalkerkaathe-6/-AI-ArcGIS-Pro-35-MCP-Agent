using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;

namespace Codex.ProLive;

internal static class TaskProgress
{
    internal const string Version = "2.2.0";   // = version in Config.daml
    internal static string Id = "", Title = "等待自动化任务", State = "idle", Message = "在 Pro 中逐步执行 · 结果保持打开", Owner = "";
    internal static string[] Steps = Array.Empty<string>(), States = Array.Empty<string>();
    internal static bool Paused, StopRequested;
    internal static DateTime Started = DateTime.UtcNow;
    internal static readonly List<string> Logs = new();
    static TaskProgressWindow? window;
    static string? tracePath;
    static long tracePosition;
    internal static bool Active => State == "running";
    internal static void Show()
    {
        if (window == null)
        {
            window = new TaskProgressWindow();
            window.Closed += (_, _) => window = null;
            new WindowInteropHelper(window).Owner = Process.GetCurrentProcess().MainWindowHandle;
        }
        window.Refresh(); window.Show();
    }
    internal static void Refresh() => window?.Refresh();
    internal static void Log(string message)
    {
        Logs.Add(DateTime.Now.ToString("HH:mm:ss") + "  " + message);
        if (Logs.Count > 150) Logs.RemoveAt(0);
    }
    internal static void BeginTrace(string path)
    {
        tracePath = path; tracePosition = 0;
        Log("GP >> Execute finite ArcPy operation"); Refresh();
    }
    internal static void ReadTrace()
    {
        if (tracePath == null || !File.Exists(tracePath)) return;
        try
        {
            using var stream = new FileStream(tracePath,FileMode.Open,FileAccess.Read,FileShare.ReadWrite | FileShare.Delete);
            stream.Seek(tracePosition,SeekOrigin.Begin);
            using var reader = new StreamReader(stream);
            bool changed = false;
            while (reader.ReadLine() is { } line)
            {
                if (!string.IsNullOrWhiteSpace(line)) { Log(line); changed = true; }
            }
            tracePosition = stream.Position;
            if (changed) Refresh();
        }
        catch (IOException) { }
    }
    internal static void EndTrace()
    {
        try { ReadTrace(); } finally { tracePath = null; }
        Log("GP << Operation returned; inspect result status"); Refresh();
    }
    internal static object Apply(JsonElement request)
    {
        string action = request.GetProperty("action").GetString()!;
        if (action == "begin")
        {
            if (Active) throw new InvalidOperationException("An existing task is active; finish or stop it before beginning another.");
            Id = request.GetProperty("task_id").GetString()!;
            Title = request.GetProperty("title").GetString()!;
            Steps = request.GetProperty("steps").EnumerateArray().Select(x => x.GetString()!).ToArray();
            if (Steps.Length is < 1 or > 30) throw new ArgumentException("Use 1..30 task steps.");
            States = Steps.Select(_ => "pending").ToArray();
            Paused = StopRequested = false; State = "running"; Started = DateTime.UtcNow; Logs.Clear();
            Owner = Clients.Name(NativeBridge.ClientOf(request));
            Message = "准备执行";
            Log("TASK >> Begin new workflow"); Show();
        }
        else if (action == "show") Show();
        else if (action != "status")
        {
            if (request.GetProperty("task_id").GetString() != Id) throw new ArgumentException("Task ID does not match the visible workflow.");
            if (action == "update")
            {
                int index = request.GetProperty("step_index").GetInt32();
                string state = request.GetProperty("state").GetString()!;
                if (index < 0 || index >= Steps.Length || state is not ("running" or "done" or "failed"))
                    throw new ArgumentException("Invalid task step/state.");
                States[index] = state;
                if (state == "failed") State = "failed";
            }
            else if (action == "finish")
            {
                if (States.Any(s => s != "done")) throw new InvalidOperationException("Cannot finish a task with incomplete steps.");
                State = "done"; Paused = false;
            }
            else if (action == "cancel") { State = "cancelled"; Paused = false; StopRequested = true; Log("TASK << Cancelled"); }
            else if (action == "log") Log(request.GetProperty("message").GetString() ?? "");
            else throw new ArgumentException("Unsupported task action.");
            if (action != "log" && request.TryGetProperty("message", out var message) && !string.IsNullOrWhiteSpace(message.GetString())) Message = message.GetString()!;
            Refresh();
        }
        return Snapshot();
    }
    internal static object Snapshot() => new {
        task_id = Id, title = Title, client = Owner, state = State, paused = Paused, stop_requested = StopRequested,
        completed = States.Count(s => s == "done"), total = Steps.Length,
        steps = Steps.Select((name, i) => new { name, state = States[i] }).ToArray(),
        message = Message, visible = window?.IsVisible ?? false, logs = Logs.TakeLast(40).ToArray()
    };
    /// <summary>window_snapshot {path} — DEVELOPMENT ONLY: renders this window (never the screen) to a PNG.</summary>
    internal static object Snapshot(string path)
    {
        var w = window ?? throw new InvalidOperationException("The window is not open.");
        w.UpdateLayout();
        var dpi = VisualTreeHelper.GetDpi(w);
        var bitmap = new System.Windows.Media.Imaging.RenderTargetBitmap((int)(w.ActualWidth * dpi.DpiScaleX), (int)(w.ActualHeight * dpi.DpiScaleY), dpi.PixelsPerInchX, dpi.PixelsPerInchY, PixelFormats.Pbgra32);
        bitmap.Render(w);
        var png = new System.Windows.Media.Imaging.PngBitmapEncoder();
        png.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bitmap));
        using var file = File.Create(path);
        png.Save(file);
        return new { snapshot = path };
    }
}

internal sealed class TaskProgressWindow : Window
{
    static readonly Brush Ink = new SolidColorBrush(Color.FromRgb(30, 66, 102));
    static readonly Brush Muted = new SolidColorBrush(Color.FromRgb(84, 117, 148));
    static readonly Brush Accent = new SolidColorBrush(Color.FromRgb(27, 123, 197));
    readonly TextBlock task = new(), status = new(), elapsed = new(), count = new(), connection = new(), details = new();
    readonly ProgressBar bar = new();
    readonly StackPanel list = new();
    readonly TextBox log = new();
    readonly Button pause = new(), stop = new();
    readonly DispatcherTimer timer = new() { Interval = TimeSpan.FromSeconds(1) };
    readonly DispatcherTimer traceTimer = new() { Interval = TimeSpan.FromMilliseconds(250) };
    readonly DispatcherTimer connectionTimer = new() { Interval = TimeSpan.FromSeconds(2) };

    static TextBlock Text(string value, double size, Brush? color = null) => new() { Text = value, FontSize = size, Foreground = color ?? Ink, TextWrapping = TextWrapping.Wrap };
    static Button Button(string label) => new() { Content = label, FontSize = 14, Padding = new Thickness(12, 6, 12, 6),
        Foreground = Ink, Background = new SolidColorBrush(Color.FromRgb(215, 235, 252)), BorderThickness = new Thickness(0), Cursor = Cursors.Hand };

    internal TaskProgressWindow()
    {
        Title = "Automatic ArcGISPro"; Width = 520; Height = 800; MinWidth=430; MinHeight=570;
        WindowStyle = WindowStyle.None; ResizeMode = ResizeMode.CanResizeWithGrip;
        Background = Brushes.AliceBlue; ShowInTaskbar = false; FontFamily = new FontFamily("Segoe UI");
        System.Windows.Shell.WindowChrome.SetWindowChrome(this,new System.Windows.Shell.WindowChrome {CaptionHeight=0,ResizeBorderThickness=new Thickness(7),GlassFrameThickness=new Thickness(0),CornerRadius=new CornerRadius(12)});
        var area = SystemParameters.WorkArea;
        Height = Math.Min(Height, area.Height - 32);
        Left = area.Right - Width - 26; Top = Math.Min(area.Top + 100, area.Bottom - Height - 16);
        var outer = new Border { CornerRadius = new CornerRadius(15), BorderThickness = new Thickness(1),
            BorderBrush = new SolidColorBrush(Color.FromRgb(166, 207, 238)), Background = new SolidColorBrush(Color.FromRgb(238, 247, 255)), Padding = new Thickness(20) };
        var root = new Grid(); outer.Child = root; Content = outer;
        foreach (var height in new[] { GridLength.Auto, new GridLength(0), GridLength.Auto, new GridLength(1,GridUnitType.Star), GridLength.Auto, GridLength.Auto })
            root.RowDefinitions.Add(new RowDefinition { Height = height });
        var header = new DockPanel { Margin = new Thickness(0, 0, 0, 16) };
        header.MouseLeftButtonDown += (_, e) => { if (e.ButtonState == MouseButtonState.Pressed) DragMove(); };
        var close = Button("×"); close.ToolTip = "隐藏悬浮窗，任务继续；可从加载项重新显示"; close.Click += (_, _) => Hide();
        DockPanel.SetDock(close, Dock.Right); header.Children.Add(close);
        var pin = Button("置顶"); pin.Margin = new Thickness(0,0,5,0); pin.Click += (_, _) => { Topmost = !Topmost; pin.Foreground = Topmost ? Accent : Ink; };
        DockPanel.SetDock(pin, Dock.Right); header.Children.Add(pin);
        var heading = Text("Automatic ArcGISPro", 20, Accent); heading.FontWeight = FontWeights.SemiBold;
        header.Children.Add(heading); root.Children.Add(header);
        header.ToolTip = "拖动标题栏移动窗口";
        task.FontSize = 16; task.Foreground = Ink; task.FontWeight = FontWeights.SemiBold; task.TextWrapping = TextWrapping.Wrap;
        task.Margin = new Thickness(0,0,0,10); Grid.SetRow(task,1); root.Children.Add(task);
        var progress = new StackPanel(); Grid.SetRow(progress,2); root.Children.Add(progress);
        status.Foreground = Muted; status.FontSize = 14; status.TextWrapping = TextWrapping.Wrap; status.Margin = new Thickness(0,0,0,10); progress.Children.Add(status);
        bar.Height = 5; bar.Maximum = 1; bar.Foreground = Accent; bar.Background = new SolidColorBrush(Color.FromRgb(205,227,246)); bar.BorderThickness = new Thickness(0); progress.Children.Add(bar);
        var stats = new DockPanel { Margin = new Thickness(0,7,0,12) }; progress.Children.Add(stats);
        elapsed.FontSize = 12; elapsed.Foreground = Muted; DockPanel.SetDock(elapsed,Dock.Right); stats.Children.Add(elapsed);
        count.FontSize = 12; count.Foreground = Accent; stats.Children.Add(count);
        log.IsReadOnly = true; log.TextWrapping = TextWrapping.Wrap; log.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
        log.Background = new SolidColorBrush(Color.FromRgb(224,239,252)); log.Foreground = Muted; log.BorderThickness = new Thickness(0); log.Padding = new Thickness(8);
        log.FontSize = 15; log.Margin = new Thickness(0,8,0,10); Grid.SetRow(log,3); root.Children.Add(log);
        log.FontFamily = new FontFamily("Consolas");
        var state = new Border { Background = new SolidColorBrush(Color.FromRgb(224,239,252)), CornerRadius = new CornerRadius(6), Padding = new Thickness(10,8,10,8), Margin = new Thickness(0,0,0,10) };
        var stateRows = new StackPanel(); state.Child = stateRows; Grid.SetRow(state,4); root.Children.Add(state);
        connection.FontSize = 14; connection.Foreground = Ink; connection.TextWrapping = TextWrapping.Wrap; stateRows.Children.Add(connection);
        var note = Text("10 分钟内发过命令的 AI 算已连接；可以同时连接多个，命令依次执行",12,Muted); note.Margin = new Thickness(0,4,0,6); stateRows.Children.Add(note);
        details.FontSize = 12; details.Foreground = Muted; details.TextWrapping = TextWrapping.Wrap; stateRows.Children.Add(details);
        var openLog = Button("打开日志"); openLog.FontSize = 13; openLog.Padding = new Thickness(10,4,10,4); openLog.Margin = new Thickness(0,8,0,0); openLog.HorizontalAlignment = HorizontalAlignment.Left;
        openLog.Click += (_, _) => OpenLog(); stateRows.Children.Add(openLog);
        var footer = new StackPanel(); Grid.SetRow(footer,5); root.Children.Add(footer);
        var actions = new StackPanel { Orientation = Orientation.Horizontal }; footer.Children.Add(actions);
        pause.Content = "暂停"; pause.Style = null; pause.Padding = new Thickness(16,6,16,6); pause.Margin = new Thickness(0,0,8,0);
        pause.Click += (_, _) => { TaskProgress.Paused = !TaskProgress.Paused; TaskProgress.Log("CONTROL >> paused = " + TaskProgress.Paused); TaskProgress.Refresh(); };
        stop.Content = "停止后续步骤"; stop.Padding = new Thickness(12,6,12,6);
        foreach (var button in new[] { pause, stop })
        {
            button.FontSize = 14; button.Foreground = Ink; button.Background = new SolidColorBrush(Color.FromRgb(215,235,252));
            button.BorderBrush = new SolidColorBrush(Color.FromRgb(166,207,238)); button.Cursor = Cursors.Hand;
        }
        stop.Click += (_, _) => { TaskProgress.StopRequested = true; TaskProgress.Paused = false; TaskProgress.Message = "已请求停止 · 当前步骤结束后不再继续"; TaskProgress.Log("CONTROL >> stop_requested = true"); TaskProgress.Refresh(); };
        actions.Children.Add(pause); actions.Children.Add(stop);
        var hint = Text("暂停/停止在当前步骤结束后生效 · 完成后保持 Pro 打开",12,Muted); hint.Margin = new Thickness(0,7,0,0); footer.Children.Add(hint);
        timer.Tick += (_, _) => elapsed.Text = "已运行 " + (DateTime.UtcNow - TaskProgress.Started).ToString(@"mm\:ss");
        timer.Start(); traceTimer.Tick += (_, _) => TaskProgress.ReadTrace(); traceTimer.Start();
        connectionTimer.Tick += (_, _) => ShowConnection(); connectionTimer.Start();
        Closed += (_, _) => { timer.Stop(); traceTimer.Stop(); connectionTimer.Stop(); };
    }
    void ShowConnection()
    {
        var running = TaskProgress.Active ? "\n  正在执行：" + TaskProgress.Owner + " · " + TaskProgress.Title + "（已 " + (DateTime.UtcNow - TaskProgress.Started).ToString(@"m\:ss") + "）" : "";
        connection.Text = Clients.Describe() + running;
        details.Text = "版本 Automatic ArcGISPro " + TaskProgress.Version + " · 工程 " + (ArcGIS.Desktop.Core.Project.Current?.Name ?? "（没有打开）")
            + "\n本次命令 " + Clients.Requests + " 条（出错 " + Clients.Failures + "）· 最后一条 " + Clients.LastCommand
            + "\n日志 " + Clients.LogFile;
    }
    static void OpenLog()
    {
        try
        {
            if (File.Exists(Clients.LogFile)) Process.Start(new ProcessStartInfo { FileName = Clients.LogFile, UseShellExecute = true });
            else MessageBox.Show("还没有日志文件：" + Clients.LogFile, "Automatic ArcGISPro");
        }
        catch (Exception e) { MessageBox.Show("打不开日志：\n" + e.Message, "Automatic ArcGISPro"); }
    }
    internal void Refresh()
    {
        task.Text = "当前任务 · " + TaskProgress.Title;
        int done = TaskProgress.States.Count(s => s == "done");
        bar.Maximum = Math.Max(1, TaskProgress.Steps.Length); bar.Value = done;
        count.Text = TaskProgress.State == "done" ? "✓ 已完成 · 页面保持打开" : $"{done} / {TaskProgress.Steps.Length} 步已完成";
        status.Text = TaskProgress.Paused ? "⏸ 已请求暂停 · 等待当前步骤完成" : TaskProgress.Message;
        pause.Content = TaskProgress.Paused ? "继续" : "暂停"; pause.IsEnabled = stop.IsEnabled = TaskProgress.Active && !TaskProgress.StopRequested;
        list.Children.Clear();
        for (int i=0;i<TaskProgress.Steps.Length;i++)
        {
            var state=TaskProgress.States[i]; string mark = state == "done" ? "✓" : state == "running" ? "▶" : state == "failed" ? "!" : "○";
            var row = Text(mark+"   "+TaskProgress.Steps[i],15,state is "done" or "running" ? Accent : Muted);
            row.Margin = new Thickness(0,6,0,6); list.Children.Add(row);
        }
        log.Text = string.Join("\n",TaskProgress.Logs); log.ScrollToEnd();
        ShowConnection();
        if (!TaskProgress.Active) timer.Stop();
        else if (!timer.IsEnabled) timer.Start();
    }
}
