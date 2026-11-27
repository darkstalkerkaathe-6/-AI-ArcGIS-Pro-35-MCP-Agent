using System.IO;

namespace Codex.ProLive;

/// <summary>
/// Which AIs (agents) are using this Pro, for the 连接状态 window. Every request carries the top-level field "client"
/// (e.g. "Claude Code"). The pipe serves one request per connection, so "connected" means: sent a request in the
/// last 10 minutes and has not said bye. Several AIs can be connected at once; changes still run one at a time.
/// </summary>
internal static class Clients
{
    internal const string Unnamed = "未署名的 Agent";
    internal static readonly TimeSpan ActiveWindow = TimeSpan.FromMinutes(10);
    internal static readonly string LogFile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ProLiveBridge", "bridge.log");

    sealed class Client
    {
        public string Name = "";
        public DateTime Since, Last;
        public string? LastStep;
        public int Commands;
        public bool Gone = true;
    }

    static readonly object Gate = new();
    static readonly Dictionary<string, Client> All = new(StringComparer.OrdinalIgnoreCase);
    static int requests, failures;
    static string lastCommand = "（还没有）";

    internal static int Requests => Volatile.Read(ref requests);
    internal static int Failures => Volatile.Read(ref failures);
    internal static string LastCommand { get { lock (Gate) return lastCommand; } }
    internal static void CountFailure() => Interlocked.Increment(ref failures);

    internal static string Name(string? raw)
    {
        var name = (raw ?? "").Trim();
        if (name.Length == 0) return Unnamed;
        return name.Length > 40 ? name[..40] : name;
    }

    /// <summary>Returns true when this AI has just connected. Only commands count; status polling keeps it connected.</summary>
    internal static bool Seen(string name, string op, bool command)
    {
        lock (Gate)
        {
            var now = DateTime.Now;
            if (!All.TryGetValue(name, out var c)) All[name] = c = new Client { Name = name };
            var fresh = c.Gone || now - c.Last > ActiveWindow;
            if (fresh) { c.Since = now; c.Commands = 0; c.LastStep = null; c.Gone = false; }
            c.Last = now;
            if (command)
            {
                c.Commands++;
                Interlocked.Increment(ref requests);
                lastCommand = op + " (" + now.ToString("HH:mm:ss") + ")";
            }
            return fresh;
        }
    }

    internal static void Step(string name, string step)
    {
        lock (Gate) { if (All.TryGetValue(name, out var c) && !string.IsNullOrWhiteSpace(step)) c.LastStep = step.Length > 60 ? step[..60] + "…" : step; }
    }

    internal static void Bye(string name)
    {
        lock (Gate) { if (All.TryGetValue(name, out var c)) c.Gone = true; }
    }

    static List<Client> Connected()
    {
        var now = DateTime.Now;
        return All.Values.Where(c => !c.Gone && now - c.Last <= ActiveWindow).OrderBy(c => c.Since).ToList();
    }

    static string Ago(TimeSpan t) => t.TotalSeconds < 60 ? Math.Max(0, (int)t.TotalSeconds) + " 秒前" : (int)t.TotalMinutes + " 分钟前";

    /// <summary>The 已连接的 AI section of the window.</summary>
    internal static string Describe()
    {
        lock (Gate)
        {
            var now = DateTime.Now;
            var list = Connected();
            var lines = new List<string> { "已连接的 AI（" + list.Count + "）" };
            if (list.Count == 0) lines.Add("  （没有）Agent 发来命令后会显示在这里");
            foreach (var c in list)
                lines.Add("  " + c.Name + " — " + Ago(now - c.Last) + "，" + c.Commands + " 条命令" + (c.LastStep == null ? "" : "，最后一步：" + c.LastStep));
            return string.Join("\n", lines);
        }
    }

    internal static object Snapshot()
    {
        lock (Gate)
        {
            var now = DateTime.Now;
            return new
            {
                clients = Connected().Select(c => new { name = c.Name, since = c.Since.ToString("HH:mm:ss"), last_seen_s = (int)(now - c.Last).TotalSeconds, commands = c.Commands, last_step = c.LastStep }).ToArray(),
                commands = Requests, failures = Failures, last_command = lastCommand, log = LogFile
            };
        }
    }
}
