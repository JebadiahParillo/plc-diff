using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using Microsoft.Win32;

namespace TiaExport
{
    /// <summary>An error the person running this can act on.</summary>
    internal sealed class UserError : Exception
    {
        public UserError(string message, Exception cause = null) : base(message, cause) { }
    }

    /// <summary>Finds and loads the TIA Openness assembly this PC's TIA Portal installed.</summary>
    internal sealed class Openness
    {
        private const string AssemblyFile = "Siemens.Engineering.dll";
        private readonly Assembly _assembly;

        private Openness(string dll)
        {
            var folder = Path.GetDirectoryName(dll);
            // Siemens.Engineering pulls in others from its own folder.
            AppDomain.CurrentDomain.AssemblyResolve += (_, e) =>
            {
                var sibling = Path.Combine(folder, new AssemblyName(e.Name).Name + ".dll");
                return File.Exists(sibling) ? Assembly.LoadFrom(sibling) : null;
            };
            _assembly = Assembly.LoadFrom(dll);
        }

        public static Openness Load(string dll) => new Openness(dll);

        public Type Type(string name) =>
            TryType(name) ?? throw new MissingMemberException("Siemens.Engineering", name);

        /// <summary>A type by its full name; null where this TIA version lacks it.</summary>
        public Type TryType(string name) => _assembly.GetType("Siemens.Engineering." + name);

        public object Enum(string type, string value) => System.Enum.Parse(Type(type), value);

        /// <summary>TIA major version to its Siemens.Engineering.dll.</summary>
        public static SortedDictionary<int, string> Installed()
        {
            var found = new SortedDictionary<int, string>();
            using (var hklm = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry64))
            using (var root = hklm.OpenSubKey(@"SOFTWARE\Siemens\Automation\Openness"))
            {
                foreach (var name in root?.GetSubKeyNames() ?? new string[0])
                {
                    if (!Version.TryParse(name, out var version)) continue;
                    var dll = FromRegistry(root, name, version.Major) ?? DefaultFolder(version);
                    if (dll != null) found[version.Major] = dll;
                }
            }
            return found;
        }

        /// <summary>One TIA version also registers the API of older ones; take only its own.</summary>
        private static string FromRegistry(RegistryKey root, string version, int major)
        {
            using (var api = root.OpenSubKey(version + @"\PublicAPI"))
            {
                var levels = (api?.GetSubKeyNames() ?? new string[0])
                    .Where(n => Version.TryParse(n, out var v) && v.Major == major).OrderByDescending(Version.Parse);
                foreach (var level in levels)
                    using (var key = api.OpenSubKey(level))
                        foreach (var value in new[] { "Siemens.Engineering", "" })
                            if (key?.GetValue(value) is string path && IsAssembly(path)) return path;
            }
            return null;
        }

        private static string DefaultFolder(Version version)
        {
            var path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
                "Siemens", "Automation", $"Portal V{version.Major}", "PublicAPI", $"V{version.Major}", AssemblyFile);
            return IsAssembly(path) ? path : null;
        }

        private static bool IsAssembly(string path) =>
            path.EndsWith(AssemblyFile, StringComparison.OrdinalIgnoreCase) && File.Exists(path);
    }
}
