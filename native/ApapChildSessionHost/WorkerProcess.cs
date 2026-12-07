using System.Diagnostics;
using System.Text.Json;

namespace Apap.ChildSession;

internal static class WorkerProcess
{
    internal static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };

    internal static async Task<T> RunElevatedAsync<T>(string exe, string[] arguments, CancellationToken cancellation)
    {
        string directory = Directory.CreateTempSubdirectory("apap-child-").FullName;
        string result = Path.Combine(directory, "result.json");
        try
        {
            var start = new ProcessStartInfo(exe) { UseShellExecute = true, Verb = "runas" };
            foreach (string argument in arguments.Append("--result").Append(result))
                start.ArgumentList.Add(argument);
            using var process = Process.Start(start) ?? throw new InvalidOperationException("Could not start elevated worker.");
            await process.WaitForExitAsync(cancellation);
            return JsonSerializer.Deserialize<T>(File.ReadAllText(result), Json)
                ?? throw new InvalidDataException("Elevated worker returned no result.");
        }
        finally
        {
            File.Delete(result);
            Directory.Delete(directory);
        }
    }

    internal static string Quote(string value)
    {
        // Windows argv parsing doubles backslashes before a quote or the closing delimiter.
        var quoted = new System.Text.StringBuilder("\"");
        int slashes = 0;
        foreach (char ch in value)
        {
            if (ch == '\\') { slashes++; continue; }
            quoted.Append('\\', ch == '"' ? slashes * 2 + 1 : slashes);
            quoted.Append(ch);
            slashes = 0;
        }
        return quoted.Append('\\', slashes * 2).Append('"').ToString();
    }
}
