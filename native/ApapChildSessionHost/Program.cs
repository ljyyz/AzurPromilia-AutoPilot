using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace Apap.ChildSession;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        var utf8 = new UTF8Encoding(false);
        using var output = TextWriter.Synchronized(new StreamWriter(Console.OpenStandardOutput(), utf8) { AutoFlush = true });
        Console.SetOut(output);

        switch (args.FirstOrDefault())
        {
            case "--repair-env-worker":
                return RunWorker(args, EnvironmentService.RepairInProcess, ex => new RepairResult(false, ex.Message), r => r.Ok);
            case "--launch-in-session":
                return RunWorker(args, () => SessionProcessLauncher.LaunchDirectInSession(ParseLaunch(args), waitForDesktop: true),
                    ex => new LaunchResult(false, 0, ex.Message), r => r.Ok);
            case "--launch-task-worker":
                return RunWorker(args, () => SessionProcessLauncher.RunSystemTask(
                    Environment.ProcessPath!, ParseLaunch(args), CancellationToken.None),
                    ex => new LaunchResult(false, 0, ex.Message), r => r.Ok);
            case "--startup-guard-worker":
                return StartupGuardLease.RunWorker(args);
            case "--self-test":
                return SelfTest();
        }
        return RunControlAsync(args).GetAwaiter().GetResult();
    }

    private static LaunchRequest ParseLaunch(string[] args) => new(uint.Parse(args[1]),
        Option(args, "--exe") ?? throw new ArgumentException("--exe is required."),
        Encoding.UTF8.GetString(Convert.FromBase64String(Option(args, "--args-b64") ?? "")),
        Option(args, "--cwd"), Option(args, "--no-window") is not null, Option(args, "--elevated") is not null);

    private static string? Option(string[] args, string name)
    {
        for (int index = 0; index < args.Length; index++)
        {
            string argument = args[index];
            if (argument is "--no-window" or "--elevated")
            {
                if (argument == name) return "";
                continue;
            }
            if (argument is not ("--parent-pid" or "--exe" or "--args-b64" or "--cwd" or "--result")) continue;
            if (++index == args.Length) throw new ArgumentException($"Missing value for {argument}.");
            if (argument == name) return args[index];
        }
        return null;
    }

    private static int RunWorker<T>(string[] args, Func<T> run, Func<Exception, T> error, Func<T, bool> ok)
    {
        T result;
        try { result = run(); }
        catch (Exception ex) { result = error(ex); }
        try
        {
            string json = JsonSerializer.Serialize(result, WorkerProcess.Json);
            if (Option(args, "--result") is { } path)
            {
                string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
                try
                {
                    File.WriteAllText(temporary, json);
                    File.Move(temporary, path, overwrite: true);
                }
                finally { File.Delete(temporary); }
            }
            else Console.WriteLine(json);
            return ok(result) ? 0 : 1;
        }
        catch (Exception ex)
        {
            Write(error(ex));
            return 1;
        }
    }

    private static int SelfTest()
    {
        try
        {
            const int Tool = 0x80, App = 0x40000, NoActivate = 0x08000000, Other = 0x100;
            nint hidden = RdpHostForm.ComputePreviewExStyle(App | Other, false);
            nint shown = RdpHostForm.ComputePreviewExStyle(hidden, true);
            if (hidden != (Tool | NoActivate | Other) || shown != (App | Other))
                throw new InvalidOperationException("Preview extended styles failed.");
            using var env = JsonDocument.Parse(JsonSerializer.Serialize(EnvironmentService.CheckEnvironment(), WorkerProcess.Json));
            if (env.RootElement.EnumerateObject().Count() != 10 || !env.RootElement.TryGetProperty("is_windows_64bit", out _))
                throw new InvalidOperationException("Environment JSON schema failed.");
            Console.WriteLine("SELF_TEST_OK");
            return 0;
        }
        catch (Exception ex)
        {
            Console.WriteLine($"SELF_TEST_FAILED: {ex.Message}");
            return 1;
        }
    }

    private static async Task<int> RunControlAsync(string[] args)
    {
        using var lifetime = new CancellationTokenSource();
        var input = new StdioController(lifetime.Token);
        try
        {
            if (Option(args, "--parent-pid") is { } parent)
            {
                if (!int.TryParse(parent, out int pid) || pid <= 0 || pid == Environment.ProcessId)
                    throw new ArgumentException("Invalid --parent-pid.");
                _ = WatchParentAsync(pid, lifetime);
            }

            try { StartupGuard.RestorePending(); }
            catch (Exception ex) { Log("warning", $"Startup app restoration: {ex.Message}"); }

            // Console streams can block synchronously on Windows pipes. Use a background reader
            // so a parent exit still shuts down the host while stdin is open.
            var lines = System.Threading.Channels.Channel.CreateBounded<string>(32);
            var reader = new Thread(() =>
            {
                try
                {
                    using var source = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
                    while (!lifetime.IsCancellationRequested && source.ReadLine() is { } line)
                        lines.Writer.WriteAsync(line, lifetime.Token).AsTask().GetAwaiter().GetResult();
                    lines.Writer.TryComplete();
                }
                catch (OperationCanceledException) { lines.Writer.TryComplete(); }
                catch (Exception ex) { lines.Writer.TryComplete(ex); }
            }) { IsBackground = true, Name = "APAP Child Session stdin" };
            reader.Start();

            await foreach (string line in lines.Reader.ReadAllAsync(lifetime.Token))
                if (await input.HandleAsync(line)) break;
            return 0;
        }
        catch (OperationCanceledException) when (lifetime.IsCancellationRequested) { return 0; }
        catch (Exception ex)
        {
            Log("error", ex.Message);
            return 1;
        }
        finally
        {
            lifetime.Cancel();
            await input.CleanupAsync();
        }
    }

    private static async Task WatchParentAsync(int pid, CancellationTokenSource lifetime)
    {
        try
        {
            using var parent = Process.GetProcessById(pid);
            await parent.WaitForExitAsync(lifetime.Token);
            lifetime.Cancel();
        }
        catch (ArgumentException) { lifetime.Cancel(); }
        catch (OperationCanceledException) { }
    }

    internal static void Log(string level, string message) =>
        Write(new { type = "event", @event = "log", level, message });

    internal static void Write<T>(T value) => Console.WriteLine(JsonSerializer.Serialize(value, WorkerProcess.Json));
}
