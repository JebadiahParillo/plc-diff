using System;
using System.IO;
using System.Text.RegularExpressions;

namespace TiaExport
{
    internal sealed class Options
    {
        public const string Usage = @"Exports the PLC program of a TIA Portal project as text files for plc-diff.

  tia-export <project> <output folder> [options]

<project>        a project archive (.zap20) or a project file (.ap20)
<output folder>  a new or empty folder, or one an earlier run made

  --compile          compile first; TIA can't export blocks that aren't compiled
  --tia-version <n>  use this TIA Portal version, such as 20
  --show-tia         show the TIA Portal window, for projects that ask for a login
  --openness <file>  use this Siemens.Engineering.dll

Works on a temporary copy: your project is never opened, changed or upgraded.
Needs TIA Portal on this PC and your Windows user in the ""Siemens TIA Openness"" group.
Exit code: 0 everything exported, 1 some blocks could not be, 2 an error.";

        public FileInfo Project { get; private set; }
        public bool IsArchive { get; private set; }
        /// <summary>The TIA version that saved the project, from its file name.</summary>
        public int ProjectVersion { get; private set; }
        public string Output { get; private set; }
        public bool Compile { get; private set; }
        public bool ShowTia { get; private set; }
        public int? TiaVersion { get; private set; }
        public string OpennessDll { get; private set; }

        public static Options Parse(string[] args)
        {
            var o = new Options();
            string project = null;
            for (var i = 0; i < args.Length; i++)
            {
                string Value() => ++i < args.Length ? args[i] : throw new UserError($"{args[i - 1]} needs a value");
                switch (args[i])
                {
                    case "--compile": o.Compile = true; break;
                    case "--show-tia": o.ShowTia = true; break;
                    case "--openness": o.OpennessDll = Path.GetFullPath(Value()); break;
                    case "--tia-version":
                        o.TiaVersion = int.TryParse(Value().TrimStart('V', 'v'), out var version)
                            ? version : throw new UserError("--tia-version needs a number, such as 20");
                        break;
                    default:
                        if (args[i].StartsWith("--")) throw new UserError($"unknown option {args[i]}; see tia-export --help");
                        if (project == null) project = args[i];
                        else if (o.Output == null) o.Output = Path.GetFullPath(args[i]);
                        else throw new UserError($"unexpected \"{args[i]}\"; put quotes around a path with spaces");
                        break;
                }
            }
            if (o.Output == null) throw new UserError("give a project and an output folder; see tia-export --help");
            o.Project = new FileInfo(Path.GetFullPath(project));
            // V15.1 writes .zap15_1.
            var kind = Regex.Match(o.Project.Extension, @"^\.(zap|ap)(\d+)(_\d+)?$", RegexOptions.IgnoreCase);
            if (!kind.Success) throw new UserError($"{o.Project.Name} is not a TIA project: expected .zap20 or .ap20 (any version)");
            if (!o.Project.Exists) throw new UserError($"{o.Project.FullName}: no such file");
            o.IsArchive = kind.Groups[1].Value.Equals("zap", StringComparison.OrdinalIgnoreCase);
            o.ProjectVersion = int.Parse(kind.Groups[2].Value);
            return o;
        }
    }
}
