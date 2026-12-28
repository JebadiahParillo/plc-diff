using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml.Linq;

namespace TiaExport
{
    /// <summary>
    /// Everything read from one project: the files, by the path they get in the
    /// output folder, and a report of each PLC and of what TIA would not export.
    /// </summary>
    internal sealed class Export
    {
        private readonly Openness _openness;
        private readonly DirectoryInfo _staging;
        private readonly object _exportOptions;
        private readonly HashSet<string> _paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        public Dictionary<string, string> Files { get; } = new Dictionary<string, string>();
        public XElement Report { get; } = new XElement("TiaExport", new XAttribute("version", 1));
        public int Plcs => Report.Elements("Plc").Count();
        public int Problems => Report.Elements("NotExported").Count();

        public Export(Openness openness, DirectoryInfo staging)
        {
            _openness = openness;
            _staging = staging;
            _exportOptions = openness.Enum("ExportOptions", "None");
        }

        public void AddProject(object project, bool compile)
        {
            foreach (var device in Devices(project))
                foreach (var item in Items(device))
                {
                    var container = Late.Service(item, _openness.Type("HW.Features.SoftwareContainer"));
                    var software = container == null ? null : Late.Get(container, "Software");
                    if (software == null) continue;
                    if (_openness.Type("SW.PlcSoftware").IsInstanceOfType(software)) AddPlc(software, item, compile);
                    else Console.Error.WriteLine($"{Late.TryGet(software, "Name")}: not a PLC, left out");
                }
        }

        private static IEnumerable<object> Devices(object project)
        {
            var groups = new Stack<object>(Late.List(project, "DeviceGroups"));
            var devices = Late.List(project, "Devices").ToList();
            var ungrouped = Late.TryGet(project, "UngroupedDevicesGroup");
            if (ungrouped != null) devices.AddRange(Late.List(ungrouped, "Devices"));
            while (groups.Count > 0)
            {
                var group = groups.Pop();
                devices.AddRange(Late.List(group, "Devices"));
                foreach (var child in Late.List(group, "Groups")) groups.Push(child);
            }
            return devices;
        }

        private static IEnumerable<object> Items(object parent) =>
            Late.List(parent, "DeviceItems").SelectMany(item => new[] { item }.Concat(Items(item)));

        private void AddPlc(object software, object item, bool compile)
        {
            var name = (string)Late.Get(software, "Name");
            Console.Error.WriteLine($"{name}: exporting");
            if (compile) Compile(name, software);
            var folder = Unique("", name);
            // Such as OrderNumber:6ES7 515-2FM02-0AB0/V3.1
            var type = Regex.Match(Late.TryGet(item, "TypeIdentifier") as string ?? "", "^OrderNumber:(.*?)(?:/(V.*))?$");
            Report.Add(new XElement("Plc", new XAttribute("name", name), new XAttribute("folder", folder),
                type.Groups[1].Success ? new XAttribute("orderNumber", type.Groups[1].Value) : null,
                type.Groups[2].Success ? new XAttribute("firmware", type.Groups[2].Value) : null));

            AddProgram(software, folder);
            if (Offers(name, software, "TechnologicalObjectGroup", "technology objects"))
                AddGroup(Late.Get(software, "TechnologicalObjectGroup"), "TechnologicalObjects", folder + "/Technology objects");

            var provider = _openness.TryType("SW.Units.PlcUnitProvider");
            if (provider == null) { NotOffered(name, "software units"); return; }
            var units = Late.Service(software, provider);
            if (units == null) return; // this PLC can't have any
            var unitGroup = Late.Get(units, "UnitGroup");
            var all = Late.List(unitGroup, "Units");
            if (Offers(name, unitGroup, "SafetyUnits", "safety units")) all = all.Concat(Late.List(unitGroup, "SafetyUnits"));
            foreach (var unit in all) AddProgram(unit, Unique(folder + "/Software units", (string)Late.Get(unit, "Name")));
        }

        /// <summary>Older TIA versions lack some parts; say so, since a program that has them would be incomplete.</summary>
        private static bool Offers(string plc, object owner, string member, string what)
        {
            if (Late.Has(owner, member)) return true;
            NotOffered(plc, what);
            return false;
        }

        private static void NotOffered(string plc, string what) =>
            Console.Error.WriteLine($"{plc}: this TIA version can't export {what}. If the project has any, they are missing here");

        private void Compile(string name, object software)
        {
            var result = Late.Call(Late.Service(software, _openness.Type("Compiler.ICompilable")), "Compile");
            Console.Error.WriteLine($"{name}: compiled, {Late.Get(result, "ErrorCount")} errors");
        }

        private void AddProgram(object owner, string folder)
        {
            AddGroup(Late.Get(owner, "BlockGroup"), "Blocks", folder + "/Program blocks");
            AddGroup(Late.Get(owner, "TypeGroup"), "Types", folder + "/PLC data types");
            AddGroup(Late.Get(owner, "TagTableGroup"), "TagTables", folder + "/PLC tags");
        }

        private void AddGroup(object group, string items, string folder)
        {
            foreach (var item in Late.List(group, items)) AddItem(item, folder);
            foreach (var child in Late.List(group, "Groups"))
                AddGroup(child, items, Unique(folder, (string)Late.Get(child, "Name")));
        }

        private void AddItem(object item, string folder)
        {
            var name = (string)Late.Get(item, "Name");
            var hidden = Late.TryGet(item, "IsKnowHowProtected") as bool? == true;
            // Under a short name first: TIA fails on paths that are too long.
            var file = new FileInfo(Path.Combine(_staging.FullName, Files.Count + ".xml"));
            string reason = null;
            try
            {
                Late.Call(item, "Export", file, _exportOptions);
                if (hidden) reason = "know-how protected, so its logic may be missing from the export";
            }
            catch (Exception e) when (IsRefusal(e))
            {
                file.Delete();
                reason = hidden ? "know-how protected"
                    : Late.TryGet(item, "IsConsistent") as bool? == false ? "not compiled in this project"
                    : "TIA refused the export";
                Console.Error.WriteLine($"{folder}/{name}: not exported, {reason}. TIA says: {e.Message.Trim()}");
            }
            file.Refresh();
            if (file.Exists)
            {
                var path = Unique(folder, name, ".xml");
                Files[path] = Tidy(file);
                Report.Add(new XElement("File", new XAttribute("path", path)));
            }
            if (reason != null)
                Report.Add(new XElement("NotExported", new XAttribute("path", $"{folder}/{name}"),
                    new XAttribute("kind", item.GetType().Name), new XAttribute("reason", reason), Fingerprint(item)));
        }

        /// <summary>
        /// TIA said no to this one object. Anything else (TIA has stopped, the disk is
        /// full) ends the run: carrying on would pass off the rest as deleted.
        /// </summary>
        private static bool IsRefusal(Exception e)
        {
            if (e.GetType().Name == "NonRecoverableException" || e.GetType().Name.EndsWith("DisposedException")) return false;
            return e.GetType().Namespace?.StartsWith("Siemens.Engineering") == true;
        }

        /// <summary>
        /// Something that differs when the hidden content does: TIA's own checksums,
        /// or the date of the last edit for a block that has none (not compiled).
        /// </summary>
        private IEnumerable<XElement> Fingerprint(object item)
        {
            try
            {
                var type = _openness.TryType("SW.FingerprintProvider");
                var provider = type == null ? null : Late.Service(item, type);
                var prints = provider == null ? new XElement[0] : ((System.Collections.IEnumerable)Late.Call(provider, "GetFingerprints"))
                    .Cast<object>().Select(f => new XElement("Fingerprint",
                        new XAttribute("id", Late.Get(f, "Id")), new XAttribute("value", Late.Get(f, "Value") ?? "")))
                    .OrderBy(f => (string)f.Attribute("id"), StringComparer.Ordinal).ToArray();
                if (prints.Length > 0) return prints;
            }
            catch (Exception e) when (IsRefusal(e)) { } // the date below stands in
            // Tag tables call it ModifiedTimeStamp.
            var date = (Late.TryGet(item, "ModifiedDate") ?? Late.TryGet(item, "ModifiedTimeStamp")) as DateTime?;
            return new[] { new XElement("Fingerprint", new XAttribute("id", "Last edit"),
                new XAttribute("value", date?.ToString("s") ?? "unknown, so a later change to it will not show")) };
        }

        /// <summary>
        /// Drops DocumentInfo (time of export, installed products), so exporting an
        /// unchanged project again leaves every file as it was and Git sees nothing.
        /// </summary>
        private static string Tidy(FileInfo file)
        {
            var text = File.ReadAllText(file.FullName);
            var tidy = new Regex(@"[ \t]*<DocumentInfo\b[^>]*?(/>|>.*?</DocumentInfo>)\r?\n?", RegexOptions.Singleline).Replace(text, "", 1);
            if (tidy != text) File.WriteAllText(file.FullName, tidy, new UTF8Encoding(true));
            return file.FullName;
        }

        /// <summary>folder/name, with name made safe as a file name and not used before.</summary>
        private string Unique(string folder, string name, string extension = "")
        {
            var safe = Regex.Replace(name, @"[<>:""/\\|?*\x00-\x1f]|^\.|[. ]$", "_");
            safe = Regex.Replace(safe, @"^(CON|PRN|AUX|NUL|COM\d|LPT\d)(?=\.|$)", "$1_", RegexOptions.IgnoreCase);
            var prefix = folder == "" ? "" : folder + "/";
            // A changed name could meet another one, so it carries a bit of the original's hash.
            if (safe != name || _paths.Contains(prefix + safe + extension)) safe += "~" + Hash(name);
            var path = prefix + safe + extension;
            for (var n = 2; !_paths.Add(path); n++) path = $"{prefix}{safe}~{n}{extension}";
            return path;
        }

        private static string Hash(string text)
        {
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(text)), 0, 3).Replace("-", "").ToLowerInvariant();
        }
    }
}
