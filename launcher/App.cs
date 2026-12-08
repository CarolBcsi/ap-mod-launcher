// AP Mod Launcher: picks the edits (model mods) and the English translation, patches them into
// the game files before the game starts (src/ap_modding/launcher_api.py does the work), starts
// the game normally and opens characters in the editor. The one thing ever loaded into the game
// is the Azur EN Patch by kowa-lski, when the player chooses it as the English translation
// (src/ap_modding/english_dll.py).
//
// The window design (MainWindow.xaml) is adapted from the Azur Promilia English patch launcher
// by kowa-lski (GNU AGPLv3); this folder is under the same licence (LICENSE).

using System;
using System.Collections;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Shell;
using System.Windows.Threading;
using Ellipse = System.Windows.Shapes.Ellipse;

[assembly: AssemblyTitle("AP Mod Launcher")]
[assembly: AssemblyProduct("AP Mod Launcher")]
[assembly: AssemblyVersion("0.1.0.0")]

namespace ApModding.Launcher {
    public static class App {
        [STAThread]
        public static int Main(string[] args) {
            // the elevated helper of "Allow FPS" (FpsPermission.RequestGrant): add the user, exit
            if (args.Length >= 2 && args[0] == "--allow-fps") return FpsPermission.Grant(args[1]);
            // the last step of a launcher update, run by a copy of this program (SelfUpdate)
            if (args.Length >= 3 && args[0] == "--apply-update") return SelfUpdate.Apply(args[1], args[2], args.Length > 3 && args[3] == "--quiet");
            // the administrator step of a start with the Azur EN Patch (EnglishStart)
            if (args.Length >= 4 && args[0] == "--english-start") return EnglishStart.Run(args[1], args[2], args[3]);
            AppContext.SetSwitch("Switch.System.Windows.DoNotScaleForDpiChanges", false);
            bool preview = args.Length >= 2 && args[0] == "--preview";
            // one launcher at a time: two would patch and restore the same game files
            bool first;
            var single = new System.Threading.Mutex(true, @"Local\APModLauncher", out first);
            if (!first && !preview) {
                MessageBox.Show("AP Mod Launcher is already open (look in the taskbar).", "AP Mod Launcher", MessageBoxButton.OK, MessageBoxImage.Information);
                return 0;
            }
            try {
                Backend.Locate();
                if (!preview) SelfUpdate.CleanTemp();
                var application = new Application();
                application.ShutdownMode = ShutdownMode.OnMainWindowClose;
                if (preview) return Preview(args);
                var controller = new LauncherWindow(false);
                application.Run(controller.Window);
                GC.KeepAlive(single);
                return 0;
            } catch (Exception error) {
                if (args.Length >= 2 && args[0] == "--preview") { File.WriteAllText(args[1] + ".error.txt", error.ToString()); return 1; }
                MessageBox.Show(error.Message, "AP Mod Launcher", MessageBoxButton.OK, MessageBoxImage.Error);
                return 1;
            }
        }

        // Renders the window to a PNG without showing it: --preview out.png [settings|updates|update]
        static int Preview(string[] args) {
            var controller = new LauncherWindow(true);
            controller.LoadNow();
            string mode = args.Length > 2 ? args[2] : "";
            if (mode == "settings" || mode == "updates") controller.ShowSettings(true);
            if (mode == "update") controller.ShowUpdate("0.9.99");
            double width = 1120, height = 660;
            var scene = (FrameworkElement)controller.Window.Content;
            if (mode == "newpack" || mode == "groups" || mode == "changeall") {   // a pack window (Packs.cs)
                scene = new Border { Background = new SolidColorBrush(Color.FromRgb(14, 27, 40)), Child = controller.PreviewDialog(mode) };
                scene.Resources.MergedDictionaries.Add(controller.Window.Resources);
                width = mode == "groups" ? 800 : 560; scene.Width = width; scene.Measure(new Size(width, 2000)); height = Math.Ceiling(scene.DesiredSize.Height);
            }
            scene.Width = width; scene.Height = height;
            scene.Measure(new Size(width, height)); scene.Arrange(new Rect(0, 0, width, height)); scene.UpdateLayout();
            if (mode == "updates") ((FrameworkElement)controller.Window.FindName("CheckUpdates")).BringIntoView();
            controller.Window.Dispatcher.Invoke(new Action(() => { }), DispatcherPriority.ApplicationIdle);
            scene.UpdateLayout();
            var bitmap = new RenderTargetBitmap((int)width, (int)height, 96, 96, PixelFormats.Pbgra32);
            bitmap.Render(scene);
            var encoder = new PngBitmapEncoder(); encoder.Frames.Add(BitmapFrame.Create(bitmap));
            using (var stream = File.Create(args[1])) encoder.Save(stream);
            return 0;
        }
    }

    public sealed class Settings {
        public string[] DisabledBackgrounds = new string[0];
        public int Background;
        public bool Follow = true;
        public string Character = "";
        public string Game = "";
        public bool Warned, Chosen;          // Chosen: Edits/English/Remove below are the player's
        public string[] Edits = new string[0];
        public bool English = true;
        public string EnglishSource = "files";   // "files": in the game files; "dll": the in-game English DLL
        public string[] Remove = new string[0];
        public bool Overlay;                 // performance overlay over the game window
        public bool AutoUpdate = true;       // look for a new launcher version at start
        public bool TranslationAutoUpdate = true;   // download a newer translation at start
        public string TranslationSource = "";        // where it comes from ("": ph1st's repository)
        public bool LiveTranslation;         // translate missing lines while playing (In-game)
        public string Pack = "";             // the pack shown and played ("": My edits)
        public Dictionary<string, string[]> PackEdits = new Dictionary<string, string[]>();   // the other packs' ticked edits
    }

    // The last step of a launcher update (src/ap_modding/selfupdate.py downloads and checks it
    // into .ap-update): a copy of this program, started from the temp folder once the launcher
    // has closed, moves the checked files into the program folder. Every file it replaces is
    // kept until the end, and on any failure everything goes back as it was.
    public static class SelfUpdate {
        const string Stage = ".ap-update";

        public static void Start(string root) {
            string self = Process.GetCurrentProcess().MainModule.FileName;
            string copy = Path.Combine(Path.GetTempPath(), "ap-mod-launcher-update-" + Guid.NewGuid().ToString("N") + ".exe");
            File.Copy(self, copy);
            string folder = Path.GetFullPath(root).TrimEnd('\\');
            Process.Start(new ProcessStartInfo(copy, "--apply-update \"" + folder + "\" " + Process.GetCurrentProcess().Id) { UseShellExecute = false });
        }

        // Copies left in the temp folder by earlier updates (a program cannot delete itself).
        public static void CleanTemp() {
            try {
                foreach (string old in Directory.GetFiles(Path.GetTempPath(), "ap-mod-launcher-update-*.exe")) {
                    try { if (File.GetCreationTimeUtc(old) < DateTime.UtcNow.AddMinutes(-2)) File.Delete(old); }
                    catch (IOException) { } catch (UnauthorizedAccessException) { }
                }
            } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }

        static string Safe(string path) {
            string[] parts = (path ?? "").Split('/');
            if (path == null || path.Length == 0 || path.IndexOf(':') >= 0 || path.IndexOf('\\') >= 0 || parts.Any(p => p.Length == 0 || p == "." || p == "..")
                || parts[0].Equals("workspace", StringComparison.OrdinalIgnoreCase) || parts[0].Equals(Stage, StringComparison.OrdinalIgnoreCase))
                throw new IOException("the update lists an unsafe path: " + path);
            return String.Join("\\", parts);
        }

        static string Sha256(string path) {
            using (var sha = System.Security.Cryptography.SHA256.Create())
            using (var stream = File.OpenRead(path))
                return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
        }

        // A file can stay locked for a moment (the closing launcher, a virus scanner).
        static void Retry(Action action) {
            for (int attempt = 0; ; attempt++) {
                try { action(); return; }
                catch (IOException) { if (attempt >= 20) throw; System.Threading.Thread.Sleep(500); }
                catch (UnauthorizedAccessException) { if (attempt >= 20) throw; System.Threading.Thread.Sleep(500); }
            }
        }

        static void Note(string root, string line) {
            try { File.AppendAllText(Path.Combine(root, "workspace", "launcher", "launcher.log"), DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) + "  " + line + Environment.NewLine, Encoding.UTF8); }
            catch (IOException) { } catch (UnauthorizedAccessException) { } catch (ArgumentException) { }
        }

        // quiet (tests): no message and no restart; the result is in the log and the exit code.
        public static int Apply(string rootText, string pidText, bool quiet) {
            string root = Path.GetFullPath(rootText);
            string stage = Path.Combine(root, Stage), backup = Path.Combine(stage, "backup");
            string exe = Path.Combine(root, "AP Mod Launcher.exe");
            var moved = new List<string[]>();   // {target, its saved copy or null, "new" when the update put it there}
            string version = "?";
            try {
                int pid;
                if (Int32.TryParse(pidText, out pid)) {
                    try { using (var old = Process.GetProcessById(pid)) old.WaitForExit(60000); }
                    catch (ArgumentException) { }   // closed already
                    catch (InvalidOperationException) { } catch (System.ComponentModel.Win32Exception) { }   // a locked file waits in Retry
                }
                var plan = new JavaScriptSerializer { MaxJsonLength = Int32.MaxValue }.Deserialize<Dictionary<string, object>>(File.ReadAllText(Path.Combine(stage, "plan.json"), Encoding.UTF8));
                version = Convert.ToString(plan["version"], CultureInfo.InvariantCulture);
                foreach (var entry in ((IEnumerable)plan["files"]).Cast<Dictionary<string, object>>()) {
                    string rel = Safe(Convert.ToString(entry["path"], CultureInfo.InvariantCulture));
                    string target = Path.Combine(root, rel), staged = Path.Combine(stage, "files", rel), saved = Path.Combine(backup, rel);
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    string keep = null;
                    if (File.Exists(target)) { Directory.CreateDirectory(Path.GetDirectoryName(saved)); Retry(() => File.Move(target, saved)); keep = saved; }
                    moved.Add(new[] { target, keep, "new" });
                    Retry(() => File.Move(staged, target));
                    if (new FileInfo(target).Length != Convert.ToInt64(entry["size"], CultureInfo.InvariantCulture) || Sha256(target) != Convert.ToString(entry["sha256"], CultureInfo.InvariantCulture))
                        throw new IOException(rel + " failed its checksum");
                }
                foreach (var item in (IEnumerable)plan["obsolete"]) {   // files the new version no longer has
                    string rel = Safe(Convert.ToString(item, CultureInfo.InvariantCulture));
                    string target = Path.Combine(root, rel), saved = Path.Combine(backup, rel);
                    if (!File.Exists(target)) continue;
                    Directory.CreateDirectory(Path.GetDirectoryName(saved));
                    Retry(() => File.Move(target, saved));
                    moved.Add(new[] { target, saved, "old" });
                }
                string list = Path.Combine(root, "release.json"), listSaved = Path.Combine(backup, "release.json");
                string listKeep = null;
                if (File.Exists(list)) { Retry(() => File.Move(list, listSaved)); listKeep = listSaved; }
                moved.Add(new[] { list, listKeep, "new" });
                File.Copy(Path.Combine(stage, "release.json"), list);
                Note(root, "updated to " + version);
            } catch (Exception error) {
                var stuck = new List<string>();
                for (int i = moved.Count - 1; i >= 0; i--) {   // undo in reverse
                    string[] step = moved[i];
                    try {
                        Retry(() => {
                            if (step[2] == "new" && File.Exists(step[0])) File.Delete(step[0]);
                            if (step[1] != null && File.Exists(step[1])) File.Move(step[1], step[0]);
                        });
                    } catch (Exception) { stuck.Add(step[0]); }   // keep undoing the rest
                }
                if (stuck.Count == 0) {
                    Note(root, "update to " + version + " failed, nothing changed: " + error.Message);
                    try { Directory.Delete(stage, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
                } else {   // keep the saved originals, out of the stage (the next update clears that)
                    string kept = Path.Combine(root, ".ap-update-kept-" + DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture));
                    try { Directory.Move(backup, kept); backup = kept; } catch (IOException) { } catch (UnauthorizedAccessException) { }
                    Note(root, "update to " + version + " failed: " + error.Message + "; could not put back " + String.Join(", ", stuck) + " (the originals are in " + backup + ")");
                }
                if (!quiet) {
                    MessageBox.Show(stuck.Count == 0
                        ? "The update could not be finished: " + error.Message + "\n\nAP Mod Launcher is unchanged and starts again now."
                        : "The update could not be finished: " + error.Message + "\n\nSome files could not be put back; their originals are in " + backup + ". Download the newest AP Mod Launcher from GitHub if it does not start.",
                        "AP Mod Launcher", MessageBoxButton.OK, MessageBoxImage.Warning);
                    Relaunch(root, exe);
                }
                return 1;
            }
            try { Directory.Delete(stage, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
            if (!quiet) Relaunch(root, exe);
            return 0;
        }

        static void Relaunch(string root, string exe) {
            try { Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true, WorkingDirectory = root }); }
            catch (Exception error) { Note(root, "could not start the launcher again: " + error.Message); }
        }
    }

    // A start with the Azur EN Patch, run as administrator by launcher_api (Windows asks): the
    // game wants administrator rights, and started without them it closes its first process
    // and starts again as administrator, which lost the patch loaded into that first process.
    // Started from here it has them from the beginning, as from the official launcher or
    // kowa-lski's (both run as administrator). Runs `launcher_api english-start` for the game
    // in gameRoot; its progress lines go to progressFile, its result (JSON) to resultFile.
    public static class EnglishStart {
        public static int Run(string gameRoot, string resultFile, string progressFile) {
            var json = new JavaScriptSerializer();
            Dictionary<string, object> result;
            int code = 0;
            try {   // only the launcher's own files are written (this runs as administrator)
                Backend.Locate();
                string allowed = Path.GetFullPath(Path.Combine(Backend.Workspace, "launcher")) + "\\";
                foreach (string file in new[] { resultFile, progressFile })
                    if (!Path.GetFullPath(file).StartsWith(allowed, StringComparison.OrdinalIgnoreCase)) return 3;
            } catch (Exception) { return 3; }
            try {
                if (!File.Exists(Path.Combine(gameRoot, "AzurPromiliaJP.exe"))) throw new InvalidOperationException("AzurPromiliaJP.exe is not in " + gameRoot);
                Backend.Game = gameRoot;
                result = Backend.RunNow(new List<string> { "english-start" }, line => {
                    try { File.AppendAllText(progressFile, line + Environment.NewLine, new UTF8Encoding(false)); }
                    catch (IOException) { } catch (UnauthorizedAccessException) { }
                });
            } catch (Exception error) {
                result = new Dictionary<string, object> { { "ok", false }, { "message", "English patch not loaded: " + error.Message } };
                code = 1;
            }
            try { File.WriteAllText(resultFile, json.Serialize(result), new UTF8Encoding(false)); }
            catch (Exception) { return 2; }
            return code;
        }
    }

    // Runs `python -m ap_modding.launcher_api ...` and reads its LOG / RESULT / FAIL lines.
    public static class Backend {
        public static string Root, Python, Game = "";
        public static string Pack = "";   // the chosen pack ("": My edits), added to every call
        public static string Workspace { get { return Path.Combine(Root, "workspace"); } }
        public static string LogPath { get { return Path.Combine(Workspace, "launcher", "launcher.log"); } }
        static readonly object logLock = new object();

        public static void Locate() {
            string dir = AppDomain.CurrentDomain.BaseDirectory;
            while (dir != null && !File.Exists(Path.Combine(dir, "src", "ap_modding", "launcher_api.py"))) dir = Path.GetDirectoryName(dir.TrimEnd('\\'));
            if (dir == null) throw new InvalidOperationException("Put AP Mod Launcher.exe in the AP-Modding folder (next to src and workspace).");
            Root = dir;
            foreach (string candidate in new[] { Path.Combine(dir, "python", "python.exe"), Path.Combine(dir, ".venv", "Scripts", "python.exe") })
                if (File.Exists(candidate)) { Python = candidate; break; }
            if (Python == null) throw new InvalidOperationException("Python was not found (python\\python.exe or .venv). Set up the AP-Modding folder first.");
            Directory.CreateDirectory(Path.GetDirectoryName(LogPath));
        }

        public static void Log(string line) {
            lock (logLock) {
                try { File.AppendAllText(LogPath, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) + "  " + line + Environment.NewLine, Encoding.UTF8); } catch (IOException) { }
            }
        }

        static string Quote(string value) {
            if (value.Length > 0 && value.IndexOfAny(new[] { ' ', '"', '\t' }) < 0) return value;
            return "\"" + value.Replace("\\\"", "\\\\\"").Replace("\"", "\\\"") + "\"";
        }

        // input: one line for the tool's standard input (a translator key: never an argument,
        // so it is not in the command line or the log)
        public static Dictionary<string, object> RunNow(IList<string> args, Action<string> progress, string input = null) {
            if (!String.IsNullOrEmpty(Pack) && !args.Contains("--pack")) args = args.Concat(new[] { "--pack", Pack }).ToList();
            var info = new ProcessStartInfo(Python, "-X utf8 -m ap_modding.launcher_api " + String.Join(" ", args.Select(Quote))) {
                UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true,
                RedirectStandardInput = input != null,
                WorkingDirectory = Root, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            string sources = Path.Combine(Root, "src");
            info.EnvironmentVariables["PYTHONPATH"] = sources;
            info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            if (!String.IsNullOrEmpty(Game)) info.EnvironmentVariables["AP_GAME_ROOT"] = Game;
            Log("> " + String.Join(" ", args));
            using (var process = Process.Start(info)) {
                if (input != null) { process.StandardInput.WriteLine(input); process.StandardInput.Close(); }
                process.ErrorDataReceived += (s, e) => { if (e.Data != null && e.Data.Trim().Length > 0) Log("  ! " + e.Data); };
                process.BeginErrorReadLine();
                Dictionary<string, object> result = null; string failure = null; string line;
                while ((line = process.StandardOutput.ReadLine()) != null) {
                    if (line.StartsWith("LOG ", StringComparison.Ordinal)) {
                        Log("  " + line.Substring(4));
                        if (progress != null && line.Trim().Length > 4 && !line.StartsWith("LOG Traceback", StringComparison.Ordinal) && !line.StartsWith("LOG   ", StringComparison.Ordinal)) progress(line.Substring(4).Trim());
                    } else if (line.StartsWith("RESULT ", StringComparison.Ordinal)) {
                        result = new JavaScriptSerializer { MaxJsonLength = Int32.MaxValue }.DeserializeObject(line.Substring(7)) as Dictionary<string, object>;
                    } else if (line.StartsWith("FAIL ", StringComparison.Ordinal)) {
                        failure = line.Substring(5); Log("  FAILED: " + failure);
                    }
                }
                process.WaitForExit();
                if (failure != null) throw new InvalidOperationException(failure);
                if (result == null) throw new InvalidOperationException("The mod tools stopped without an answer. See the launcher log (Settings).");
                return result;
            }
        }

        public static Task<Dictionary<string, object>> Run(IList<string> args, Action<string> progress, string input = null) {
            return Task.Run(() => RunNow(args, progress, input));
        }

        public static bool GameRunning() {
            var found = Process.GetProcessesByName("AzurPromiliaJP");
            foreach (var p in found) p.Dispose();
            return found.Length > 0;
        }

        public static string Text(IDictionary<string, object> data, string key) {
            object value; return data != null && data.TryGetValue(key, out value) && value != null ? Convert.ToString(value, CultureInfo.InvariantCulture) : "";
        }
        public static IEnumerable<object> List(IDictionary<string, object> data, string key) {
            object value;
            if (data == null || !data.TryGetValue(key, out value) || value == null) return new object[0];
            var items = value as IEnumerable;
            return items == null || value is string ? new object[0] : items.Cast<object>();
        }

        public static Settings LoadSettings() {
            try {
                var value = new JavaScriptSerializer().Deserialize<Settings>(File.ReadAllText(Path.Combine(Workspace, "launcher", "settings.json"), Encoding.UTF8));
                if (value == null) return new Settings();
                if (value.DisabledBackgrounds == null) value.DisabledBackgrounds = new string[0];
                if (value.Character == null) value.Character = "";
                if (value.Game == null) value.Game = "";
                if (value.Edits == null) value.Edits = new string[0];
                if (value.Remove == null) value.Remove = new string[0];
                if (value.Pack == null) value.Pack = "";
                if (value.PackEdits == null) value.PackEdits = new Dictionary<string, string[]>();
                return value;
            } catch (Exception) { return new Settings(); }
        }
        public static void SaveSettings(Settings value) {
            try { File.WriteAllText(Path.Combine(Workspace, "launcher", "settings.json"), new JavaScriptSerializer().Serialize(value), Encoding.UTF8); } catch (IOException) { }
        }
    }

    sealed class Edit {
        public string Name, Summary, Character, Id, ArtId, Source;
        public string[] Outfit;
        public double Modified;
        public ToggleButton Row;
    }

    public sealed partial class LauncherWindow {   // packs: Packs.cs
        public readonly Window Window;
        readonly bool preview;
        readonly Settings settings;
        readonly DispatcherTimer poll = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
        readonly DispatcherTimer rotation = new DispatcherTimer { Interval = TimeSpan.FromSeconds(30) };
        readonly List<Edit> edits = new List<Edit>();
        HashSet<string> ticked = new HashSet<string>();
        Dictionary<string, object> installed;   // what launcher_api state reported as installed
        string[] backgrounds = new string[0];
        string shownBackground;
        bool ready, busy, running, syncing, tilesBuilt, englishAvailable, gameOk;
        bool patchAvailable;   // the in-game English (english_dll.py)
        string englishNote = "", patchNote = "", patchFolder = "";
        string englishStatus = "";   // what became of the Azur EN Patch at the last start
        string updateVersion;   // a newer launcher this copy can update itself to (selfupdate.py)
        string translationVersion = "", translationCredits = "";   // translation_db.py
        bool checkingTranslation;
        Dictionary<string, object> lastResult;   // the answer of the last Run
        bool watching, seen;      // started from here: put the originals back when the game closes
        bool closeNow;            // closing after the originals were put back
        PerformanceOverlay overlay;   // shown over the game while it runs (Overlay setting)
        bool fpsGranted;          // "Allow FPS" done in this Windows sign-in (takes effect at the next)
        string problem;           // the last error of a start-up or status check, until it works again
        DateTime startedAt;
        int goneTicks;

        T Element<T>(string name) where T : class { return Window.FindName(name) as T; }
        ToggleButton Toggle(string name) { return Element<ToggleButton>(name); }
        void Text(string name, string text) { Element<TextBlock>(name).Text = text; }
        void Message(string title, string text) {
            Text("StatusLabel", title); Text("StatusMessage", text);
            Element<TextBlock>("StatusMessage").ToolTip = String.IsNullOrEmpty(text) ? null : text;
        }
        void Dot(string colour) { Element<Ellipse>("StatusDot").Fill = new SolidColorBrush((Color)ColorConverter.ConvertFromString(colour)); }

        public LauncherWindow(bool preview) {
            this.preview = preview;
            settings = Backend.LoadSettings();
            Backend.Pack = settings.Pack;   // every call of the mod tools is about this pack
            using (var stream = File.OpenRead(Path.Combine(Backend.Root, "launcher", "MainWindow.xaml"))) Window = (Window)XamlReader.Load(stream);
            WindowChrome.SetWindowChrome(Window, new WindowChrome { CaptionHeight = 0, ResizeBorderThickness = new Thickness(6), GlassFrameThickness = new Thickness(0), CornerRadius = new CornerRadius(12), UseAeroCaptionButtons = false });
            string icon = Path.Combine(Backend.Root, "launcher", "App.ico");
            if (File.Exists(icon)) using (var stream = File.OpenRead(icon)) Window.Icon = BitmapFrame.Create(stream, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            var area = SystemParameters.WorkArea;
            Window.Width = Math.Min(1120, area.Width * 0.92); Window.Height = Math.Min(660, area.Height * 0.9);
            Window.MinWidth = Math.Min(900, Window.Width); Window.MinHeight = Math.Min(520, Window.Height);
            Window.WindowStartupLocation = WindowStartupLocation.CenterScreen;

            Element<FrameworkElement>("Brand").MouseLeftButtonDown += (s, e) => { if (e.ClickCount == 2) Window.WindowState = Window.WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized; else Window.DragMove(); };
            Element<FrameworkElement>("Header").MouseLeftButtonDown += (s, e) => { if (e.OriginalSource is Grid) Window.DragMove(); };
            Element<Button>("CloseButton").Click += (s, e) => Window.Close();
            Element<Button>("MinimizeButton").Click += (s, e) => Window.WindowState = WindowState.Minimized;
            Element<Button>("SettingsButton").Click += (s, e) => ShowSettings(true);
            Element<Button>("DismissSettings").Click += (s, e) => ShowSettings(false);
            Element<Button>("PrimaryButton").Click += async (s, e) => await Apply(true);
            Element<Button>("BrowseGame").Click += async (s, e) => { if (!busy && await PickGame()) { ShowSettings(false); await Initialize(); } };
            Element<Button>("EditButton").Click += async (s, e) => await EditCharacter();
            Element<Button>("RestoreButton").Click += async (s, e) => {
                if (MessageBox.Show(Window, "Put the original game files back (no edits, no English)?", "Restore original game files", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
                ShowSettings(false); await Run("RESTORING ORIGINAL FILES", new List<string> { "restore" }, "ORIGINAL FILES RESTORED");
            };
            Element<Button>("AllEdits").Click += (s, e) => TickAll(true);
            Element<Button>("NoEdits").Click += (s, e) => TickAll(false);
            WirePacks();
            Element<Button>("OpenGame").Click += (s, e) => OpenFolder(Element<TextBox>("GamePath").Text);
            Element<Button>("OpenEdits").Click += (s, e) => OpenFolder(Path.Combine(Backend.Workspace, "mods"));
            Element<Button>("OpenLibrary").Click += (s, e) => OpenFolder(Path.Combine(Backend.Workspace, "characters"));
            Element<Button>("OpenLog").Click += (s, e) => { if (File.Exists(Backend.LogPath)) Process.Start(new ProcessStartInfo("notepad.exe", "\"" + Backend.LogPath + "\"")); };
            Element<Button>("ReloadArt").Click += async (s, e) => await LoadArt(true);
            Element<Button>("AllBackgrounds").Click += (s, e) => { settings.DisabledBackgrounds = new string[0]; Save(); UpdateRotation(); SyncTiles(); };
            var follow = Toggle("FollowToggle");
            follow.IsChecked = settings.Follow;
            follow.Checked += (s, e) => { settings.Follow = true; Save(); };
            follow.Unchecked += (s, e) => { settings.Follow = false; Save(); };
            var overlayToggle = Toggle("OverlayToggle");
            overlayToggle.IsChecked = settings.Overlay;
            overlayToggle.Checked += (s, e) => {   // off by default; on only after the warning
                if (MessageBox.Show(Window, "The performance overlay is a separate window drawn on top of the game. Nothing is loaded into the game, but anti-cheat software (ACE) might still detect it: cheat overlays are windows on top of the game too.\n\nUse it at your own risk. Turn it on?", "Performance overlay", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes) {
                    overlayToggle.IsChecked = false;
                    return;
                }
                settings.Overlay = true; Save(); SyncOverlay();
            };
            overlayToggle.Unchecked += (s, e) => { settings.Overlay = false; Save(); SyncOverlay(); };
            Element<Button>("AllowFps").Click += async (s, e) => await AllowFps();
            foreach (string name in new[] { "EnglishToggle", "RemoveSkirts", "RemoveTails", "Transparency" }) {
                Toggle(name).Checked += (s, e) => UpdateState();
                Toggle(name).Unchecked += (s, e) => UpdateState();
            }
            var englishFiles = Element<RadioButton>("EnglishFiles");
            englishFiles.Checked += (s, e) => UpdateState();
            Element<RadioButton>("EnglishDll").Checked += (s, e) => {
                if (syncing) return;
                UpdateState();
            };
            var liveToggle = Toggle("LiveToggle");
            liveToggle.IsChecked = settings.LiveTranslation;
            liveToggle.Checked += (s, e) => { settings.LiveTranslation = true; Save(); };
            liveToggle.Unchecked += (s, e) => { settings.LiveTranslation = false; Save(); };
            Element<Button>("UpdateButton").Click += async (s, e) => await UpdateLauncher();
            Element<Button>("CheckUpdates").Click += async (s, e) => await CheckLauncherUpdate(true);
            var autoUpdate = Toggle("AutoUpdateToggle");
            autoUpdate.IsChecked = settings.AutoUpdate;
            autoUpdate.Checked += (s, e) => { settings.AutoUpdate = true; Save(); };
            autoUpdate.Unchecked += (s, e) => { settings.AutoUpdate = false; Save(); };
            Element<Button>("CheckTranslation").Click += async (s, e) => await CheckTranslation(true);
            Element<Button>("ScanText").Click += async (s, e) => await ScanText();
            Element<ComboBox>("TranslatorChoice").SelectionChanged += (s, e) => TranslatorFields();
            Element<Button>("SaveTranslator").Click += async (s, e) => await SaveTranslator();
            Element<Button>("TranslateMissing").Click += async (s, e) => await TranslateMissing();
            Element<Button>("OpenScan").Click += (s, e) => OpenFolder(Path.Combine(Backend.Workspace, "translation"));
            var translationAuto = Toggle("TranslationAutoToggle");
            translationAuto.IsChecked = settings.TranslationAutoUpdate;
            translationAuto.Checked += (s, e) => { settings.TranslationAutoUpdate = true; Save(); };
            translationAuto.Unchecked += (s, e) => { settings.TranslationAutoUpdate = false; Save(); };
            Element<TextBox>("TranslationSource").Text = settings.TranslationSource ?? "";
            Element<Button>("PatchFolder").Click += (s, e) => OpenFolder(patchFolder);
            Element<ComboBox>("CharacterChoice").SelectionChanged += (s, e) => {
                var item = Element<ComboBox>("CharacterChoice").SelectedItem as ComboBoxItem;
                if (item == null) return;
                var data = (Dictionary<string, object>)item.Tag;
                settings.Character = Backend.Text(data, "id") + "/" + Backend.Text(data, "skin");
                if (ready) { Save(); ShowCharacter(Backend.Text(data, "art_id")); }
            };
            Window.KeyDown += (s, e) => { if (e.Key == Key.Escape && Element<Grid>("SettingsOverlay").Visibility == Visibility.Visible) ShowSettings(false); };
            Window.Activated += async (s, e) => {   // new exports appear
                if (!ready || busy) return;
                try { await Refresh(false); }
                catch (Exception error) { Backend.Log("refresh: " + error.Message); problem = error.Message; UpdateState(); }
            };
            Window.Closing += async (s, e) => {
                if (closeNow) return;
                if (busy) {
                    if (MessageBox.Show(Window, "Work is still running. Close anyway?", "AP Mod Launcher", MessageBoxButton.YesNo) != MessageBoxResult.Yes) e.Cancel = true;
                    return;
                }
                if (!watching) return;
                if (!Backend.GameRunning()) {   // the game has just closed, its files are still patched
                    e.Cancel = true;
                    await RestoreAfterGame();
                    if (watching) MessageBox.Show(Window, "The original game files could not be put back yet. They are put back the next time you open this launcher.", "AP Mod Launcher", MessageBoxButton.OK, MessageBoxImage.Warning);
                    closeNow = true;
                    Window.Close();
                    return;
                }
                if (MessageBox.Show(Window, "The game is still running with your edits.\n\nKeep this launcher open (minimised is fine): it puts the original game files back when the game closes.\n\nClose anyway? The originals are then put back the next time you open the launcher.", "AP Mod Launcher", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes) e.Cancel = true;
            };
            Window.Closed += (s, e) => { poll.Stop(); rotation.Stop(); if (overlay != null) { overlay.Dispose(); overlay = null; } };
            poll.Tick += async (s, e) => {
                bool now = Backend.GameRunning();
                if (now != running) { running = now; UpdateState(); SyncOverlay(); }
                if (!watching || busy) return;
                if (now) { seen = true; goneTicks = 0; return; }
                goneTicks++;
                // closed for 10 seconds (a restarting game comes back sooner), or never appeared
                if ((seen && goneTicks >= 5) || (!seen && (DateTime.Now - startedAt).TotalSeconds > 180)) await RestoreAfterGame();
            };
            rotation.Tick += (s, e) => NextBackground();

            LoadBackgrounds();
            if (!preview) Window.Loaded += async (s, e) => await Initialize();
        }

        // ------------------------------------------------------------------ start-up
        async Task Initialize() {
            busy = true; Busy(true); ready = false;
            Message("PREPARING LAUNCHER", "Reading your edits and the game files…");
            try {
                gameOk = await UseGame(settings.Game) || await PickGame();
                if (!gameOk) { Message("GAME FOLDER NEEDED", "Open Settings and choose the folder with AzurPromiliaJP.exe."); Dot("#F0A79F"); return; }
                var state = await Backend.Run(new List<string> { "state" }, null);
                Fill(state, true);
                if (settings.AutoUpdate) { var newer = CheckLauncherUpdate(false); }   // in the background
                if (settings.TranslationAutoUpdate) { var words = CheckTranslation(false); }   // in the background
                if (installed != null) {
                    if (Backend.GameRunning()) { watching = true; seen = true; startedAt = DateTime.Now; }
                    else {
                        Message("RESTORING", "Putting back the original game files from the last session…");
                        Fill(await Backend.Run(new List<string> { "restore" }, null), false);
                    }
                }
                if (Backend.Text(state, "setup_needed") == "True" && !watching) {   // reads the original files
                    Message("FIRST START", "Getting the game files and characters ready…");
                    Fill(await Backend.Run(new List<string> { "setup" }, line => Window.Dispatcher.BeginInvoke(new Action(() => {
                        if (line.StartsWith("Backgrounds ready", StringComparison.Ordinal)) { LoadBackgrounds(); tilesBuilt = false; Element<UniformGrid>("BackgroundChoices").Children.Clear(); }
                        else Message("FIRST START", line + "   You can minimise the launcher meanwhile.");
                    }))), false);
                    LoadBackgrounds(); tilesBuilt = false; Element<UniformGrid>("BackgroundChoices").Children.Clear();
                }
                if (backgrounds.Length == 0) await LoadArt(false);
                FillCharacters(await Backend.Run(new List<string> { "characters" }, null));
            } catch (Exception error) {
                problem = error.Message;
                Message("SETUP NEEDED", error.Message); Dot("#F0A79F");
            } finally { busy = false; Busy(false); ready = true; poll.Start(); UpdateState(); }
        }

        async Task<bool> UseGame(string folder) {
            try {
                var result = await Backend.Run(new List<string> { "check-game", "--file", folder }, null);
                settings.Game = Backend.Text(result, "game"); Backend.Game = settings.Game; Save();
                return true;
            } catch (Exception) { return false; }
        }

        async Task<bool> PickGame() {
            var picker = new Microsoft.Win32.OpenFileDialog { Title = "Choose the game: AzurPromiliaJP.exe in the AZUPRO_JP folder", Filter = "Azur Promilia|AzurPromiliaJP.exe", CheckFileExists = true };
            if (Directory.Exists(settings.Game)) picker.InitialDirectory = settings.Game;
            while (picker.ShowDialog(Window) == true) {
                if (await UseGame(Path.GetDirectoryName(picker.FileName))) return true;
                MessageBox.Show(Window, "That folder is not a complete Azur Promilia (JP) installation. Choose AzurPromiliaJP.exe in the AZUPRO_JP folder.", "Choose the game");
            }
            return false;
        }

        // For --preview: the same, synchronously.
        public void LoadNow() {
            Fill(Backend.RunNow(new List<string> { "state" }, null), true);
            FillCharacters(Backend.RunNow(new List<string> { "characters" }, null));
            gameOk = true; ready = true; UpdateState();
        }

        async Task Refresh(bool first) {
            var state = await Backend.Run(new List<string> { "state" }, null);
            problem = null;
            Fill(state, first);
        }

        void Fill(Dictionary<string, object> state, bool first) {
            Element<TextBox>("GamePath").Text = Backend.Text(state, "game");
            Text("VersionText", "This is version " + Backend.Text(state, "version") + ".");
            Text("GameLabel", Backend.Text(state, "game"));
            installed = state.ContainsKey("installed") ? state["installed"] as Dictionary<string, object> : null;
            englishAvailable = Backend.Text(state, "english") == "True";
            englishNote = Backend.Text(state, "english_note");
            Element<RadioButton>("EnglishFiles").IsEnabled = englishAvailable;
            FillTranslation(state.ContainsKey("translation") ? state["translation"] as Dictionary<string, object> : null, Backend.Text(state, "credits"));
            if (first) FillTranslator(state.ContainsKey("translator") ? state["translator"] as Dictionary<string, object> : null);
            FillPatch(state);
            bool chosenPack = FillPacks(state);
            var current = Selection();
            if (first) {
                if (!settings.Chosen && current != null) {   // the first time: what is installed now
                    settings.Edits = Backend.List(current, "mods").Select(m => (string)m).ToArray();
                    settings.English = Backend.Text(current, "english") == "True";
                    settings.Remove = Backend.List(current, "remove").Select(m => (string)m).ToArray();
                }
                ticked = new HashSet<string>(settings.Edits);
                syncing = true;
                Toggle("EnglishToggle").IsChecked = settings.English;
                Element<RadioButton>(settings.EnglishSource == "dll" ? "EnglishDll" : "EnglishFiles").IsChecked = true;
                Toggle("RemoveSkirts").IsChecked = settings.Remove.Contains("skirt");
                Toggle("RemoveTails").IsChecked = settings.Remove.Contains("tail");
                Toggle("Transparency").IsChecked = !settings.Remove.Contains("fade");
                syncing = false;
                settings.Chosen = true;
            }
            if (!chosenPack) { UpdateState(); return; }   // the edits of another pack: not shown
            var list = Backend.List(state, "mods").OfType<Dictionary<string, object>>().Select(m => new Edit {
                Name = Backend.Text(m, "name"), Summary = Backend.Text(m, "summary"), Character = Backend.Text(m, "character"), Id = Backend.Text(m, "id"), ArtId = Backend.Text(m, "art_id"), Source = Backend.Text(m, "source"),
                Outfit = Backend.List(m, "outfit").Select(o => (string)o).ToArray(),
                Modified = Double.Parse(Backend.Text(m, "mtime") == "" ? "0" : Backend.Text(m, "mtime"), CultureInfo.InvariantCulture)
            }).ToList();
            bool same = list.Count == edits.Count && list.Zip(edits, (a, b) => a.Name == b.Name && a.Summary == b.Summary && a.Source == b.Source && a.Modified == b.Modified).All(x => x);
            if (!same || first || packSwitched) BuildEditRows(list);   // packs share edit names
            packSwitched = false;
            UpdateState();
        }

        // A newer launcher on GitHub: a banner with an Update button (selfupdate.py). In the
        // background at start (Settings: Launcher updates), or from Settings > Check now.
        async Task CheckLauncherUpdate(bool manual) {
            if (preview) return;
            if (manual) Text("UpdateStatus", "Looking for a new version…");
            try {
                var result = await Backend.Run(new List<string> { "update-check" }, null);
                bool newer = Backend.Text(result, "available") == "True";
                ShowUpdate(newer && Backend.Text(result, "installable") == "True" ? Backend.Text(result, "version") : null);
                if (manual) Text("UpdateStatus", updateVersion != null ? "Version " + updateVersion + " is out: press Update at the top."
                    : newer ? "Version " + Backend.Text(result, "version") + " is out, but this copy cannot update itself: download it from GitHub."
                    : "This is the newest version.");
            } catch (Exception error) {
                Backend.Log("update-check: " + error.Message);
                if (manual) Text("UpdateStatus", "Could not look for a new version: " + error.Message);
            }
        }

        // The banner at the top: the version this copy can update to, or null (hidden).
        public void ShowUpdate(string version) {
            updateVersion = version;
            Element<FrameworkElement>("UpdateBanner").Visibility = version != null ? Visibility.Visible : Visibility.Collapsed;
            if (version != null) Text("UpdateText", "Version " + version + " is out");
        }

        async Task UpdateLauncher() {
            if (busy || updateVersion == null) return;
            if (Backend.GameRunning()) {
                MessageBox.Show(Window, "Close the game first. The launcher puts the original game files back when the game closes; it updates after that.", "Update AP Mod Launcher", MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }
            if (MessageBox.Show(Window, "Update AP Mod Launcher to version " + updateVersion + "?\n\nThe launcher downloads the update, closes and starts again updated, usually within a minute. Your edits, characters and settings stay as they are.", "Update AP Mod Launcher", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
            if (!await Run("UPDATING THE LAUNCHER", new List<string> { "update-prepare" }, "UPDATE READY")) return;
            if (Backend.Text(lastResult, "ready") != "True") { Element<FrameworkElement>("UpdateBanner").Visibility = Visibility.Collapsed; return; }
            try {
                SelfUpdate.Start(Backend.Root);
                closeNow = true;
                Window.Close();
            } catch (Exception error) {
                MessageBox.Show(Window, "The update could not start: " + error.Message, "Update AP Mod Launcher", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        }

        // The translation database (translation_db.py): its version in Settings and the tooltip
        // of the "Game files" choice.
        void FillTranslation(Dictionary<string, object> info, string credits) {
            if (info == null) return;
            if (credits != null) translationCredits = credits;
            translationVersion = Backend.Text(info, "version");
            int lines;
            Int32.TryParse(Backend.Text(info, "entries"), NumberStyles.Integer, CultureInfo.InvariantCulture, out lines);
            string origin = Backend.Text(info, "from");
            bool ph1st = origin == "" || origin.Contains("/ph1-st/ap-mod-launcher/");
            string from = Backend.Text(info, "source") == "downloaded" ? (ph1st ? "downloaded from GitHub" : "downloaded from " + origin) : "shipped with this launcher";
            string lore = Backend.Text(info, "lore") != "" && Backend.Text(info, "lore") != "0" ? " With its lore book (story, characters, world, every name), which translators read first." : "";
            Text("TranslationText", translationVersion == "" ? "No translation on this PC: press Check now."
                : "Version " + translationVersion + ", " + lines.ToString("N0", CultureInfo.InvariantCulture) + " lines, " + from + "." + lore + " New versions follow game updates.");
            Element<RadioButton>("EnglishFiles").ToolTip = "The launcher's translation" + (translationVersion != "" ? " (version " + translationVersion + ")" : "") + ", patched into the game files when you press Start and taken out when the game closes. Nothing is loaded into the game." + (translationCredits != "" ? "\n\n" + translationCredits : "");
        }

        // Asks GitHub for a newer translation and downloads it (translation_db.update): in the
        // background at start (Settings: Translation), or from Settings > Check now.
        async Task CheckTranslation(bool manual) {
            if (preview || checkingTranslation) return;
            checkingTranslation = true;
            Element<Button>("CheckTranslation").IsEnabled = false;
            if (manual) Text("TranslationStatus", "Looking for a new version…");
            if (manual) {   // the source as typed now
                settings.TranslationSource = Element<TextBox>("TranslationSource").Text.Trim();
                Save();
            }
            var args = new List<string> { "translation-update" };
            if (!String.IsNullOrEmpty(settings.TranslationSource)) { args.Add("--source"); args.Add(settings.TranslationSource); }
            try {
                var result = await Backend.Run(args, null);
                FillTranslation(result, null);
                if (manual || Backend.Text(result, "updated") == "True") Text("TranslationStatus", Backend.Text(result, "message"));
                if (Backend.Text(result, "updated") == "True" && ready && !busy) await Refresh(false);
            } catch (Exception error) {
                Backend.Log("translation-update: " + error.Message);
                if (manual) Text("TranslationStatus", "Could not look for a new version: " + error.Message);
            } finally {
                checkingTranslation = false;
                Element<Button>("CheckTranslation").IsEnabled = true;
            }
        }

        // Settings > Translation > Scan game text (launcher_api translation-scan): how many of
        // the game's lines the translation has; the missing ones go to workspace\translation.
        async Task ScanText() {
            if (busy) return;
            Text("ScanStatus", "Reading the game's text, about a minute…");
            Element<Button>("ScanText").IsEnabled = false;
            try {
                if (!await Run("SCANNING GAME TEXT", new List<string> { "translation-scan" }, "SCAN DONE")) {
                    Text("ScanStatus", "The scan stopped: " + Element<TextBlock>("StatusMessage").Text);
                    return;
                }
                var scan = lastResult != null && lastResult.ContainsKey("scan") ? lastResult["scan"] as Dictionary<string, object> : null;
                Text("ScanStatus", ScanSummary(scan));
                Element<Button>("OpenScan").Visibility = scan != null ? Visibility.Visible : Visibility.Collapsed;
            } finally {
                Element<Button>("ScanText").IsEnabled = true;
            }
        }

        // Settings > Translation > Translator (translators.py): which one translates the lines a
        // scan finds without English. The stored key is never shown; a new one replaces it.
        Dictionary<string, object> translatorKinds = new Dictionary<string, object>();

        void FillTranslator(Dictionary<string, object> info) {
            if (info == null) return;
            var choice = Element<ComboBox>("TranslatorChoice");
            var kinds = info.ContainsKey("providers") ? info["providers"] as Dictionary<string, object> : null;
            if (kinds != null && choice.Items.Count == 0) {
                translatorKinds = kinds;
                choice.Items.Add(new ComboBoxItem { Content = "None (missing lines stay Japanese)", Tag = "" });
                foreach (var kind in kinds) choice.Items.Add(new ComboBoxItem { Content = Backend.Text(kind.Value as Dictionary<string, object>, "label"), Tag = kind.Key });
            }
            string provider = Backend.Text(info, "provider");
            syncing = true;
            choice.SelectedItem = choice.Items.Cast<ComboBoxItem>().FirstOrDefault(i => (string)i.Tag == provider) ?? (choice.Items.Count > 0 ? choice.Items[0] : null);
            Element<TextBox>("TranslatorModel").Text = Backend.Text(info, "model");
            Element<TextBox>("TranslatorUrl").Text = Backend.Text(info, "url");
            syncing = false;
            TranslatorFields();
            Text("TranslatorStatus", provider == "" ? "" : Backend.Text(info, "has_key") == "True" ? "A key is stored for this translator, encrypted for your Windows account." : "No key stored for this translator yet.");
        }

        // Shows the fields the chosen translator needs, with its defaults where they are empty.
        void TranslatorFields() {
            if (syncing) return;
            var item = Element<ComboBox>("TranslatorChoice").SelectedItem as ComboBoxItem;
            string provider = item != null ? (string)item.Tag : "";
            var kind = translatorKinds.ContainsKey(provider) ? translatorKinds[provider] as Dictionary<string, object> : null;
            bool model = provider == "claude" || provider == "openai";
            Element<FrameworkElement>("TranslatorModelRow").Visibility = model ? Visibility.Visible : Visibility.Collapsed;
            Element<FrameworkElement>("TranslatorUrlRow").Visibility = provider == "openai" ? Visibility.Visible : Visibility.Collapsed;
            Element<FrameworkElement>("TranslatorKeyRow").Visibility = provider != "" ? Visibility.Visible : Visibility.Collapsed;
            Element<Button>("TranslateMissing").IsEnabled = provider != "";
            if (kind == null) return;
            var modelBox = Element<TextBox>("TranslatorModel");
            var urlBox = Element<TextBox>("TranslatorUrl");
            if (model && modelBox.Text.Trim() == "") modelBox.Text = Backend.Text(kind, "model");
            if (provider == "openai" && urlBox.Text.Trim() == "") urlBox.Text = Backend.Text(kind, "url");
            Element<PasswordBox>("TranslatorKey").ToolTip = provider == "openai" ? "Only if the server needs one (local servers usually do not)" : "Stored encrypted for your Windows account; leave empty to keep the stored key";
        }

        async Task SaveTranslator() {
            var item = Element<ComboBox>("TranslatorChoice").SelectedItem as ComboBoxItem;
            string provider = item != null ? (string)item.Tag : "";
            var args = new List<string> { "translator-save", "--provider", provider, "--model", Element<TextBox>("TranslatorModel").Text.Trim(), "--url", Element<TextBox>("TranslatorUrl").Text.Trim() };
            Element<Button>("SaveTranslator").IsEnabled = false;
            try {
                var result = await Backend.Run(args, null, Element<PasswordBox>("TranslatorKey").Password);
                Element<PasswordBox>("TranslatorKey").Clear();
                FillTranslator(result);
                if (provider == "") Text("TranslatorStatus", "No translator: lines without English stay Japanese until the translation has them.");
            } catch (Exception error) {
                Text("TranslatorStatus", "Not saved: " + error.Message);
            } finally {
                Element<Button>("SaveTranslator").IsEnabled = true;
            }
        }

        // Shows how many lines (and for Claude about what it costs) before anything is sent.
        async Task TranslateMissing() {
            if (busy) return;
            Dictionary<string, object> plan;
            try { plan = await Backend.Run(new List<string> { "translation-estimate" }, null); }
            catch (Exception error) { Text("TranslatorStatus", error.Message); return; }
            if (Count(plan, "lines") == "0") { Text("TranslatorStatus", "Nothing to translate: the last scan found no missing lines."); return; }
            string usd = Backend.Text(plan, "usd");
            bool reads = Backend.Text(plan, "lore") == "True";
            string question = "Translate " + Count(plan, "lines") + " lines (" + Count(plan, "characters") + " characters) with " + Backend.Text(plan, "label") + "?"
                + (reads ? "\n\nFirst the new lines are read into the lore book (new names, story, characters, world); then they are translated with it." : "")
                + (usd != "" ? "\n\nThat costs about $" + usd + " on your Anthropic account." : "")
                + "\n\nThe lines and the lines around them are sent to the translator. The English stays on this PC (workspace\\translation\\local.jsonl" + (reads ? ", the lore book's additions in lore-local.jsonl" : "") + ") and is used from the next Start. To share it with everyone, send " + (reads ? "both files" : "the file") + " to the translation's GitHub repository.";
            if (MessageBox.Show(Window, question, "Translate missing lines", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
            if (await Run("TRANSLATING MISSING LINES", new List<string> { "translation-translate" }, "TRANSLATION DONE"))
                Text("TranslatorStatus", (lastResult != null && lastResult.ContainsKey("names") ? "The lore book learned " + Count(lastResult, "names") + " new names. " : "") + Count(lastResult, "translated") + " lines translated, " + Count(lastResult, "skipped") + " developer labels left as they are, " + Count(lastResult, "failed") + " failed the checks and stay Japanese.");
        }

        static string ScanSummary(Dictionary<string, object> scan) {
            if (scan == null) return "";
            var places = scan.ContainsKey("places") ? scan["places"] as Dictionary<string, object> : null;
            var parts = new List<string>();
            foreach (var place in new[] { new[] { "game", "Game text" }, new[] { "menu", "menus" }, new[] { "startup", "start-up messages" }, new[] { "sdk", "account screens" } }) {
                var counts = places != null && places.ContainsKey(place[0]) ? places[place[0]] as Dictionary<string, object> : null;
                if (counts != null) parts.Add(place[1] + " " + Count(counts, "translated") + " of " + Count(counts, "japanese"));
            }
            return "In English: " + String.Join(", ", parts) + " Japanese lines.\n" + Count(scan, "missing") + " lines are missing (" + Count(scan, "missing_characters") + " characters). " + Count(scan, "labels") + " Chinese developer labels without English are listed apart (labels.jsonl); the game shows few of them.";
        }

        static string Count(Dictionary<string, object> data, string key) {
            long value;
            Int64.TryParse(Backend.Text(data, key), NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
            return value.ToString("N0", CultureInfo.InvariantCulture);
        }

        // The in-game English's part of a state (english_dll.py): is the DLL here, what it is
        // made for, its credits and folder.
        void FillPatch(Dictionary<string, object> state) {
            var patch = state.ContainsKey("english_dll") ? state["english_dll"] as Dictionary<string, object> : null;
            if (patch == null) return;
            patchAvailable = Backend.Text(patch, "available") == "True";
            patchNote = Backend.Text(patch, "note");
            patchFolder = Backend.Text(patch, "folder");
            Text("PatchCredits", Backend.Text(patch, "credits"));
            Element<RadioButton>("EnglishDll").ToolTip = "The same translation, loaded into the game while it runs: it also covers text the game puts together itself, and with live translation (Settings > Translation) new lines too. F9 switches English and Japanese.\n\nLoaded into the game when it starts from here (DLL injection, like XXMI mods); the game's anti-cheat (ACE) could detect it. Use at your own risk.";
            Element<Button>("PatchFolder").IsEnabled = Directory.Exists(patchFolder);
            Text("PatchStatus", patchAvailable ? "Made for the game build " + Backend.Text(patch, "client") + "; a launcher update follows game updates." : patchNote);
        }

        // Live translation (english_dll.live_session): runs while the game does, after a start
        // with the in-game English; its progress shows while the game runs.
        string liveStatus = "";
        async Task LiveTranslation() {
            liveStatus = "Live translation on.   ";
            try {
                var result = await Backend.Run(new List<string> { "live-translate" }, line => Window.Dispatcher.BeginInvoke(new Action(() => { liveStatus = line + "   "; UpdateState(); })));
                Backend.Log("live-translate: " + Backend.Text(result, "translated") + " lines translated" + (Backend.Text(result, "message") != "" ? " (" + Backend.Text(result, "message") + ")" : ""));
            } catch (Exception error) {
                Backend.Log("live-translate: " + error.Message);
            } finally {
                liveStatus = "";
            }
        }

        void BuildEditRows(List<Edit> list) {
            var panel = Element<StackPanel>("EditList");
            panel.Children.Clear(); edits.Clear();
            ticked.IntersectWith(list.Select(e => e.Name));
            if (list.Count == 0) {
                panel.Children.Add(new TextBlock { Text = "No edits yet. Choose a character on the left and select Edit, then save your edit in the editor.", TextWrapping = TextWrapping.Wrap, Foreground = Brush("#93A6B3"), FontSize = 12, Margin = new Thickness(0, 12, 0, 0) });
            }
            foreach (var edit in list) {
                var title = new TextBlock { Text = edit.Name, FontSize = 13, Foreground = Brush("#F0EEE6"), TextTrimming = TextTrimming.CharacterEllipsis };
                var detail = new TextBlock { Text = (edit.Character != "" ? edit.Character + " · " : "") + edit.Summary, FontSize = 11, Foreground = Brush("#93A6B3"), TextTrimming = TextTrimming.CharacterEllipsis };
                var texts = new StackPanel(); texts.Children.Add(title); texts.Children.Add(detail);
                var content = new Grid();
                content.ColumnDefinitions.Add(new ColumnDefinition());
                content.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                content.Children.Add(texts);
                if (edit.Source != "") {
                    var pencil = new Button { Style = (Style)Window.FindResource("IconButton"), Width = 30, Height = 28, ToolTip = "Open this edit in the editor",
                        Content = new TextBlock { FontFamily = new FontFamily("Segoe MDL2 Assets"), Text = "", FontSize = 13, Foreground = Brush("#B9C9D2") } };
                    string source = edit.Source;
                    pencil.Click += async (s, e) => { e.Handled = true; await Run("OPENING THE EDITOR", new List<string> { "edit", "--file", source }, "EDITOR OPEN"); };
                    Grid.SetColumn(pencil, 1);
                    content.Children.Add(pencil);
                }
                var row = new ToggleButton { Style = (Style)Window.FindResource("Switch"), Content = content, Margin = new Thickness(0, 6, 0, 0), IsChecked = ticked.Contains(edit.Name), ToolTip = edit.Name + "\n" + edit.Summary };
                var current = edit;
                row.Checked += (s, e) => { if (syncing) return; ticked.Add(current.Name); OnePerOutfit(current); ShowCharacter(current.ArtId); UpdateState(); };
                row.Unchecked += (s, e) => { if (syncing) return; ticked.Remove(current.Name); UpdateState(); };
                edit.Row = row; edits.Add(edit); panel.Children.Add(row);
            }
        }

        // Two edits of the same outfit cannot be loaded together: the newer choice wins.
        void OnePerOutfit(Edit chosen) {
            syncing = true;
            foreach (var other in edits)
                if (other != chosen && ticked.Contains(other.Name) && other.Outfit.Intersect(chosen.Outfit).Any()) { ticked.Remove(other.Name); other.Row.IsChecked = false; }
            syncing = false;
        }

        void TickAll(bool on) {
            ticked.Clear();
            if (on) {
                var taken = new HashSet<string>();
                foreach (var edit in edits.OrderByDescending(e => e.Modified))
                    if (!edit.Outfit.Any(taken.Contains)) { ticked.Add(edit.Name); foreach (var part in edit.Outfit) taken.Add(part); }
            }
            syncing = true;
            foreach (var edit in edits) edit.Row.IsChecked = ticked.Contains(edit.Name);
            syncing = false;
            UpdateState();
        }

        void FillCharacters(Dictionary<string, object> data) {
            characterData = data;   // the groups window offers them as new members
            var box = Element<ComboBox>("CharacterChoice");
            box.Items.Clear();
            ComboBoxItem select = null;
            foreach (var c in Backend.List(data, "characters").OfType<Dictionary<string, object>>()) {
                string id = Backend.Text(c, "id"), name = Backend.Text(c, "name"), skin = Backend.Text(c, "skin");
                string label = (name == id ? "Character " + id : name) + "  ·  outfit " + skin.Substring(skin.LastIndexOf('_') + 1);
                var item = new ComboBoxItem { Content = label, Tag = c, ToolTip = Backend.Text(c, "prepared") == "True" ? "Ready to edit" : "Prepared from the game files the first time (about a minute)" };
                box.Items.Add(item);
                if (settings.Character == id + "/" + skin) select = item;
            }
            if (box.Items.Count > 0) box.SelectedItem = select ?? box.Items[0];
        }

        // ------------------------------------------------------------------ state
        Dictionary<string, object> Wanted() {
            var remove = new List<string>();
            if (Toggle("RemoveSkirts").IsChecked == true) remove.Add("skirt");
            if (Toggle("RemoveTails").IsChecked == true) remove.Add("tail");
            if (Toggle("Transparency").IsChecked != true) remove.Add("fade");
            bool english = Toggle("EnglishToggle").IsChecked == true, patch = Element<RadioButton>("EnglishDll").IsChecked == true;
            return new Dictionary<string, object> {
                { "mods", edits.Where(e => ticked.Contains(e.Name)).Select(e => e.Name).ToList() },
                { "english", english && !patch && englishAvailable },
                { "english_dll", english && patch },
                { "remove", remove }
            };
        }

        Dictionary<string, object> Selection() {
            object value;
            return installed != null && installed.TryGetValue("selection", out value) ? value as Dictionary<string, object> : null;
        }

        void UpdateState() {
            if (syncing) return;
            int on = edits.Count(e => ticked.Contains(e.Name));
            Text("EditsCount", edits.Count == 0 ? "" : on + " of " + edits.Count + " on");
            string label = installed != null ? Backend.Text(installed, "label") : "";
            Text("InstalledLabel", installed != null ? "Game files: patched (" + label + ")" : "Game files: original");
            if (settings.Chosen && !preview) {
                var want = Wanted();
                settings.Edits = ((List<string>)want["mods"]).ToArray();
                settings.English = Toggle("EnglishToggle").IsChecked == true;
                settings.EnglishSource = Element<RadioButton>("EnglishDll").IsChecked == true ? "dll" : "files";
                settings.Remove = ((List<string>)want["remove"]).ToArray();
                Save();
            }
            bool englishOn = Toggle("EnglishToggle").IsChecked == true, patchChosen = Element<RadioButton>("EnglishDll").IsChecked == true;
            Element<FrameworkElement>("EnglishChoice").Visibility = englishOn ? Visibility.Visible : Visibility.Collapsed;
            Text("EnglishNote", patchChosen
                ? patchNote
                : (englishAvailable ? "Translation " + translationVersion + ", patched into the game files while you play." : englishNote));
            if (busy || !ready) return;
            Element<Button>("PrimaryButton").IsEnabled = !running && gameOk;
            Element<Button>("EditButton").IsEnabled = gameOk;
            Text("PrimaryText", running ? "Running" : "Start");
            Element<Button>("RestoreButton").IsEnabled = !running && installed != null;
            if (running && watching) { Message("GAME RUNNING", englishStatus + liveStatus + "Your edits are active. Keep this window open: the original files go back when the game closes."); Dot("#A9D6C2"); }
            else if (running) { Message("GAME RUNNING", "Started outside this launcher, so without your edits."); Dot("#D6C49C"); }
            else if (!gameOk) { Message("GAME FOLDER NEEDED", "Open Settings and choose the folder with AzurPromiliaJP.exe."); Dot("#F0A79F"); }
            else if (!String.IsNullOrEmpty(problem)) { Message("SOMETHING WENT WRONG", problem + "   Details: Settings > Launcher log."); Dot("#F0A79F"); }
            else { Message("READY", "Your edits are added when you press Start and removed when the game closes."); Dot("#A9D6C2"); }
        }

        void Busy(bool value) {
            Element<ProgressBar>("Activity").Visibility = value ? Visibility.Visible : Visibility.Hidden;
            foreach (string name in new[] { "PrimaryButton", "EditButton", "RestoreButton", "BrowseGame", "AllEdits", "NoEdits", "ReloadArt", "PackPrev", "PackNext", "PackNew", "PackGroups", "ChangeAll", "PackDelete" }) Element<Control>(name).IsEnabled = !value;
            Element<FrameworkElement>("EditList").IsEnabled = !value;
        }

        // ------------------------------------------------------------------ actions
        async Task Apply(bool start) {
            if (busy) return;
            if (Backend.GameRunning()) { running = true; UpdateState(); return; }
            var want = Wanted();
            var args = new List<string> { "apply" };
            var mods = (List<string>)want["mods"];
            if (mods.Count > 0) { args.Add("--mods"); args.AddRange(mods); }
            if ((bool)want["english_dll"]) args.Add("--english-dll");
            else if ((bool)want["english"]) args.Add("--english");
            var remove = (List<string>)want["remove"];
            if (remove.Count > 0) { args.Add("--remove"); args.AddRange(remove); }
            // the pack whose edits are shown (and ticked): "" is My edits
            args.Add("--pack"); args.Add(PackName() == DefaultPack ? "" : PackName());
            if (start) args.Add("--launch");
            englishStatus = "";
            if (await Run("STARTING", args, "GAME STARTED") && start) {
                watching = true; seen = false; goneTicks = 0; startedAt = DateTime.Now;
                var loaded = lastResult != null && lastResult.ContainsKey("english_dll_result") ? lastResult["english_dll_result"] as Dictionary<string, object> : null;
                if (loaded != null) englishStatus = Backend.Text(loaded, "message") + "   ";
                Message("GAME STARTED", englishStatus + "Your edits are active. Keep this window open: the original files go back when the game closes.");
                if (loaded != null && Backend.Text(loaded, "ok") != "True") Dot("#D6C49C");
                if (loaded != null && Backend.Text(loaded, "ok") == "True" && settings.LiveTranslation) { var live = LiveTranslation(); }   // in the background
            }
        }

        async Task EditCharacter() {
            var item = Element<ComboBox>("CharacterChoice").SelectedItem as ComboBoxItem;
            if (item == null || busy) return;
            var c = (Dictionary<string, object>)item.Tag;
            await Run("OPENING THE EDITOR", new List<string> { "edit", "--id", Backend.Text(c, "id"), "--skin", Backend.Text(c, "skin") }, "EDITOR OPEN");
            ((Dictionary<string, object>)item.Tag)["prepared"] = "True";
        }

        async Task<bool> Run(string title, List<string> args, string done, string input = null) {
            busy = true; Busy(true); Message(title, "Please wait a moment…"); Dot("#D6C49C");
            try {
                var result = await Backend.Run(args, line => Window.Dispatcher.BeginInvoke(new Action(() => Message(title, line))), input);
                lastResult = result;
                busy = false; Busy(false);
                if (result.ContainsKey("installed")) Fill(result, false);
                else await Refresh(false);
                Message(done, args[0] == "edit" ? "Save your edit in the editor; it appears in this list." : Element<TextBlock>("StatusMessage").Text);
                if (args[0] != "edit" && args[0] != "apply") UpdateState();
                return true;
            } catch (Exception error) {
                busy = false; Busy(false);
                Message("ACTION NEEDED", error.Message); Dot("#F0A79F");
                MessageBox.Show(Window, error.Message, "AP Mod Launcher", MessageBoxButton.OK, MessageBoxImage.Information);
                return false;
            }
        }

        // The overlay runs while the game does and the switch is on (it shows itself only while
        // the game window is in front).
        void SyncOverlay() {
            if (preview) return;
            bool want = settings.Overlay && running;
            if (want && overlay == null) {
                try { overlay = new PerformanceOverlay("AzurPromiliaJP"); overlay.Start(); }
                catch (Exception error) { Backend.Log("overlay: " + error.Message); overlay = null; }
            } else if (!want && overlay != null) { overlay.Dispose(); overlay = null; }
        }

        void UpdateFpsNote() {
            bool allowed = FpsPermission.HasPermission();
            Text("FpsNote", allowed ? "FPS is allowed on this PC."
                : fpsGranted ? "Allowed. Sign out of Windows and back in (or restart the PC) for FPS to appear."
                : "FPS needs Windows' permission to read frame timings, the same one the Xbox Game Bar asks for. Windows asks for admin approval once; sign out of Windows and back in afterwards.");
            Element<Button>("AllowFps").Visibility = allowed || fpsGranted ? Visibility.Collapsed : Visibility.Visible;
        }

        async Task AllowFps() {
            if (MessageBox.Show(Window, "FPS in the performance overlay needs Windows' permission to read frame timings.\n\nThis adds your Windows account to the built-in group \"Performance Log Users\", the same permission the Xbox Game Bar asks for to show FPS. Windows asks for admin approval. Nothing is installed and nothing touches the game.\n\nSign out of Windows and back in afterwards (or restart the PC).\n\nContinue?", "Allow FPS", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
            bool done = await Task.Run(() => FpsPermission.RequestGrant());
            if (done) {
                fpsGranted = true;
                MessageBox.Show(Window, "Done. Sign out of Windows and back in (or restart the PC); after that the overlay shows FPS.", "Allow FPS", MessageBoxButton.OK, MessageBoxImage.Information);
            } else MessageBox.Show(Window, "FPS was not allowed: the admin approval was cancelled or Windows refused it.", "Allow FPS", MessageBoxButton.OK, MessageBoxImage.Information);
            UpdateFpsNote();
        }

        // The game is gone: put the original files back. On failure it stays watched and the
        // poll tries again 10 seconds later, so nothing is reported as restored when it isn't.
        async Task RestoreAfterGame() {
            busy = true; Busy(true); Dot("#D6C49C");
            Message("GAME CLOSED", "Putting back the original game files…");
            try {
                Fill(await Backend.Run(new List<string> { "restore" }, null), false);
                watching = false; englishStatus = "";
                Message("GAME CLOSED", "The original game files are back. Press Start to play again.");
            } catch (Exception error) {
                Backend.Log("restore after the game: " + error.Message);
                seen = true; goneTicks = 0;
                Message("NOT RESTORED YET", error.Message + "   Trying again in a few seconds: keep the launcher open.");
                Dot("#F0A79F");
            } finally { busy = false; Busy(false); if (!watching) UpdateState(); }
        }

        static void OpenFolder(string path) {
            if (Directory.Exists(path)) Process.Start(new ProcessStartInfo(path) { UseShellExecute = true });
        }

        public void ShowSettings(bool show) {
            if (show) { BuildTiles(); UpdateFpsNote(); }
            Element<Grid>("SettingsOverlay").Visibility = show ? Visibility.Visible : Visibility.Collapsed;
            Element<Button>("PrimaryButton").IsDefault = !show;
        }

        void Save() { if (!preview) Backend.SaveSettings(settings); }
        static Brush Brush(string colour) { return new SolidColorBrush((Color)ColorConverter.ConvertFromString(colour)); }

        // ------------------------------------------------------------------ backgrounds
        // workspace\launcher\backgrounds\<id>_<Name>.jpg, saved from the game by `launcher_api art`.
        static string ArtFolder { get { return Path.Combine(Backend.Workspace, "launcher", "backgrounds"); } }

        void LoadBackgrounds() {
            backgrounds = Directory.Exists(ArtFolder) ? Directory.GetFiles(ArtFolder, "*.jpg").OrderBy(f => f, StringComparer.OrdinalIgnoreCase).ToArray() : new string[0];
            var enabled = Enabled();
            if (enabled.Length == 0) return;
            int first = preview ? Array.FindIndex(enabled, f => Path.GetFileName(f).StartsWith("108001_", StringComparison.Ordinal)) : settings.Background % enabled.Length;
            if (first < 0) first = 0;
            settings.Background = (first + 1) % enabled.Length; Save();
            shownBackground = enabled[first];
            Element<Image>("Artwork").Source = Picture(shownBackground, 0);
            UpdateRotation();
        }

        async Task LoadArt(bool rebuild) {
            if (rebuild) { busy = true; Busy(true); }
            try {
                Message("GETTING BACKGROUNDS", "Saving character art from your game files…");
                await Backend.Run(new List<string> { "art" }, null);
                LoadBackgrounds();
                tilesBuilt = false; Element<UniformGrid>("BackgroundChoices").Children.Clear();
                if (Element<Grid>("SettingsOverlay").Visibility == Visibility.Visible) BuildTiles();
            } catch (Exception error) { Backend.Log("backgrounds: " + error.Message); }
            finally { if (rebuild) { busy = false; Busy(false); UpdateState(); } }
        }

        static ImageSource Picture(string path, int width) {
            var image = new BitmapImage(); image.BeginInit(); image.CacheOption = BitmapCacheOption.OnLoad;
            if (width > 0) image.DecodePixelWidth = width;
            image.UriSource = new Uri(path); image.EndInit(); image.Freeze(); return image;
        }
        static string ArtKey(string path) { return Path.GetFileNameWithoutExtension(path); }
        static string Label(string path) {
            string name = ArtKey(path); int cut = name.IndexOf('_');
            if (cut > 0 && name.Substring(0, cut).All(Char.IsDigit)) name = name.Substring(cut + 1);
            return name.Replace('_', ' ');
        }
        string[] Enabled() {
            var on = backgrounds.Where(b => Array.IndexOf(settings.DisabledBackgrounds, ArtKey(b)) < 0).ToArray();
            return on.Length > 0 ? on : backgrounds;
        }
        void UpdateRotation() { if (!preview && Enabled().Length > 1) rotation.Start(); else rotation.Stop(); }

        void ShowBackground(string next) {
            if (next == null || next == shownBackground) return;
            var current = Element<Image>("Artwork"); var fading = Element<Image>("ArtworkFading");
            shownBackground = next;
            fading.Source = current.Source;
            current.Source = Picture(next, 0);
            fading.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(1, 0, TimeSpan.FromSeconds(1.6)) { EasingFunction = new SineEase() });
        }
        void NextBackground() {
            var enabled = Enabled();
            if (enabled.Length > 0) ShowBackground(enabled[(Array.IndexOf(enabled, shownBackground) + 1) % enabled.Length]);
        }
        // The character of the edit (or outfit) just chosen, when that setting is on.
        void ShowCharacter(string id) {
            if (!settings.Follow || String.IsNullOrEmpty(id)) return;
            var match = backgrounds.FirstOrDefault(b => Path.GetFileName(b).StartsWith(id + "_", StringComparison.Ordinal));
            if (match != null) { ShowBackground(match); if (rotation.IsEnabled) { rotation.Stop(); rotation.Start(); } }
        }

        void BuildTiles() {
            if (tilesBuilt) return;
            tilesBuilt = true;
            var panel = Element<UniformGrid>("BackgroundChoices");
            bool any = backgrounds.Length > 0;
            foreach (string name in new[] { "BackgroundHeader", "BackgroundChoices", "FollowToggle" }) Element<FrameworkElement>(name).Visibility = any ? Visibility.Visible : Visibility.Collapsed;
            foreach (string path in backgrounds) {
                string key = ArtKey(path), file = path;
                var tile = new ToggleButton { Content = Label(path), Style = (Style)Window.FindResource("BackgroundTile"), Tag = path, ToolTip = Label(path), Background = new ImageBrush(Picture(path, 240)) { Stretch = Stretch.UniformToFill } };
                tile.Checked += (s, e) => {
                    if (syncing) return;
                    settings.DisabledBackgrounds = settings.DisabledBackgrounds.Where(o => o != key).ToArray();
                    Save(); UpdateRotation(); SyncTiles();
                };
                tile.Unchecked += (s, e) => {
                    if (syncing) return;
                    var enabled = Enabled();
                    if (enabled.Length == 1 && enabled[0] == file) { SyncTiles(); return; }
                    settings.DisabledBackgrounds = settings.DisabledBackgrounds.Concat(new[] { key }).Distinct().ToArray();
                    Save(); UpdateRotation(); SyncTiles();
                    if (shownBackground == file) NextBackground();
                };
                panel.Children.Add(tile);
            }
            SyncTiles();
        }
        void SyncTiles() {
            var enabled = Enabled();
            Text("BackgroundCount", enabled.Length + " of " + backgrounds.Length + " on");
            Element<Button>("AllBackgrounds").Visibility = enabled.Length == backgrounds.Length ? Visibility.Collapsed : Visibility.Visible;
            syncing = true;
            try { foreach (var tile in Element<UniformGrid>("BackgroundChoices").Children.OfType<ToggleButton>()) tile.IsChecked = Array.IndexOf(enabled, (string)tile.Tag) >= 0; }
            finally { syncing = false; }
        }
    }
}
