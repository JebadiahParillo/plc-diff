using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;

namespace TiaExport
{
    internal static class Program
    {
        [STAThread] // TIA's own login windows need it
        private static int Main(string[] args)
        {
            Encoding before = null;
            try
            {
                before = Console.OutputEncoding;
                Console.OutputEncoding = new UTF8Encoding(false);
            }
            catch (IOException) { } // started without a console
            try { return Guarded(args); }
            finally { if (before != null) Console.OutputEncoding = before; } // it outlives us in cmd
        }

        private static int Guarded(string[] args)
        {
            if (args.Length == 0 || args.Contains("--help") || args.Contains("-h"))
            {
                Console.WriteLine(Options.Usage);
                return args.Length == 0 ? 2 : 0;
            }
            try
            {
                return Run(Options.Parse(args));
            }
            catch (UserError e)
            {
                Console.Error.WriteLine($"tia-export: {e.Message}");
            }
            catch (Exception e)
            {
                Console.Error.WriteLine($"tia-export: {Explain(e)}");
            }
            return 2;
        }

        private static int Run(Options options)
        {
            var output = new OutputFolder(options.Output); // refuse a wrong folder before the slow part
            var (dll, upgrade) = PickVersion(options);
            var temp = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "tia-export-" + Guid.NewGuid().ToString("N").Substring(0, 8)));
            try
            {
                var export = Read(options, Openness.Load(dll), upgrade, temp);
                if (export.Plcs == 0) throw new UserError($"{options.Project.Name} has no PLC in it; the output folder was left as it was");
                if (export.Files.Count == 0 && export.Problems > 0)
                    throw new UserError("TIA exported nothing, for the reasons above; the output folder was left as it was");
                output.Update(export);
                Console.WriteLine($"{export.Files.Count} files from {export.Plcs} PLC(s) in {options.Output}");
                if (export.Problems == 0) return 0;
                Console.WriteLine($"{export.Problems} not exported in full; listed in {OutputFolder.ReportName}, where plc-diff reports a change to them");
                if (export.Report.Elements("NotExported").Any(p => ((string)p.Attribute("reason")).StartsWith("not compiled")) && !options.Compile)
                    Console.WriteLine("Run again with --compile to export the ones that were not compiled.");
                return 1;
            }
            finally
            {
                Delete(temp);
            }
        }

        /// <summary>The TIA to use, and whether it has to upgrade the (temporary) project.</summary>
        private static (string dll, bool upgrade) PickVersion(Options options)
        {
            if (options.OpennessDll != null)
                return (options.OpennessDll, options.TiaVersion.HasValue && options.TiaVersion != options.ProjectVersion);
            var installed = Openness.Installed();
            if (installed.Count == 0)
                throw new UserError("no TIA Portal with Openness found on this PC. Add \"TIA Portal Openness\" in the TIA Portal setup (V21 and later aren't supported yet)");
            var have = string.Join(", ", installed.Keys.Select(v => "V" + v));
            var version = options.TiaVersion ?? (installed.ContainsKey(options.ProjectVersion) ? options.ProjectVersion : installed.Keys.Last());
            if (!installed.ContainsKey(version)) throw new UserError($"TIA Portal V{version} isn't on this PC (found {have})");
            if (version < options.ProjectVersion)
                throw new UserError($"{options.Project.Name} needs TIA Portal V{options.ProjectVersion} or later (found {have})");
            return (installed[version], version != options.ProjectVersion);
        }

        private static Export Read(Options options, Openness openness, bool upgrade, DirectoryInfo temp)
        {
            var path = options.IsArchive ? options.Project : CopyProject(options.Project, temp);
            Console.Error.WriteLine("Starting TIA Portal. If a window asks for \"Openness access\", choose \"Yes to all\".");
            var mode = openness.Enum("TiaPortalMode", options.ShowTia ? "WithUserInterface" : "WithoutUserInterface");
            using (var tia = (IDisposable)Late.New(openness.Type("TiaPortal"), mode))
            {
                var projects = Late.Get(tia, "Projects");
                if (upgrade) Console.Error.WriteLine($"Upgrading a temporary copy from V{options.ProjectVersion}.");
                object project;
                try
                {
                    project = options.IsArchive
                        ? Late.Call(projects, upgrade ? "RetrieveWithUpgrade" : "Retrieve", path, temp.CreateSubdirectory("p"))
                        : Late.Call(projects, upgrade ? "OpenWithUpgrade" : "Open", path);
                }
                catch (Exception e) when (!(e is MissingMemberException))
                {
                    throw new UserError($"TIA could not open {options.Project.Name}: {Explain(e)}\n" +
                        "If the project asks for a user name and password, try --show-tia.", e);
                }
                var export = new Export(openness, temp.CreateSubdirectory("x"));
                export.AddProject(project, options.Compile);
                Late.Call(project, "Close"); // never saved
                return export;
            }
        }

        /// <summary>An .ap file only points at the folder around it, so that whole folder is copied.</summary>
        private static FileInfo CopyProject(FileInfo project, DirectoryInfo temp)
        {
            if (!Directory.Exists(Path.Combine(project.DirectoryName, "System")))
                throw new UserError($"{project.Name} is only a pointer; the project is the whole folder TIA saved it in, and that isn't here. Use that folder, or an archive (.zap)");
            var target = temp.CreateSubdirectory("p").FullName;
            var source = project.DirectoryName.TrimEnd(Path.DirectorySeparatorChar); // S:\ ends in one
            try
            {
                foreach (var folder in Directory.GetDirectories(project.DirectoryName, "*", SearchOption.AllDirectories))
                    Directory.CreateDirectory(target + folder.Substring(source.Length));
                foreach (var file in Directory.GetFiles(project.DirectoryName, "*", SearchOption.AllDirectories))
                {
                    var copy = target + file.Substring(source.Length);
                    File.Copy(file, copy);
                    File.SetAttributes(copy, FileAttributes.Normal); // a read-only one can't be opened or upgraded
                }
            }
            catch (IOException e)
            {
                throw new UserError($"could not copy the project: {e.Message} If it is open in TIA Portal, close it first", e);
            }
            return new FileInfo(Path.Combine(target, project.Name));
        }

        private static string Explain(Exception e)
        {
            var text = $"{e.Message.Trim()} ({e.GetType().Name})";
            for (var cause = e.InnerException; cause != null; cause = cause.InnerException) text += $"\n  {cause.Message.Trim()}";
            if (e.GetType().Name == "EngineeringSecurityException")
                text += "\nAdd your Windows user to the local group \"Siemens TIA Openness\", then sign out and in again. " +
                        "If it is in the group already, run this again and choose \"Yes to all\" in TIA's \"Openness access\" window.";
            return text;
        }

        private static void Delete(DirectoryInfo temp)
        {
            for (var attempt = 1; ; attempt++) // TIA lets go of its files a moment after it closes
            {
                try
                {
                    foreach (var file in temp.GetFiles("*", SearchOption.AllDirectories)) file.Attributes = FileAttributes.Normal;
                    temp.Delete(recursive: true);
                    return;
                }
                catch (Exception e) when (e is IOException || e is UnauthorizedAccessException)
                {
                    if (attempt == 10)
                    {
                        Console.Error.WriteLine($"could not delete the temporary copy in {temp.FullName}; delete it by hand");
                        return;
                    }
                    Thread.Sleep(500);
                }
            }
        }
    }
}
