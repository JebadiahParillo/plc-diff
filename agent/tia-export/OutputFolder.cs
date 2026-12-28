using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Xml;
using System.Xml.Linq;

namespace TiaExport
{
    /// <summary>
    /// The folder a project's export lives in, normally inside a Git repo. The
    /// report in it marks the folder as ours; without one, nothing is touched.
    /// </summary>
    internal sealed class OutputFolder
    {
        public const string ReportName = "tia-export.xml";
        private readonly string _root;
        /// <summary>What earlier runs wrote, by path in the folder. Nothing else in it is ours.</summary>
        private readonly HashSet<string> _written = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        public OutputFolder(string root)
        {
            _root = root;
            if (File.Exists(root)) throw new UserError($"{root} is a file, not a folder");
            if (!Directory.Exists(root)) return;
            var report = Path.Combine(root, ReportName);
            if (!File.Exists(report))
            {
                if (Directory.EnumerateFileSystemEntries(root).Any())
                    throw new UserError($"{root} holds other files. Give a new or empty folder, or one an earlier run made");
                return;
            }
            try
            {
                foreach (var file in XDocument.Load(report).Root.Elements("File"))
                    _written.Add(Inside((string)file.Attribute("path")));
            }
            catch (XmlException e)
            {
                throw new UserError($"{report} is damaged ({e.Message}). Restore it from Git, or export to a new folder", e);
            }
        }

        /// <summary>A path from the report, refused if it leads out of the folder.</summary>
        private string Inside(string path)
        {
            var full = Path.GetFullPath(Path.Combine(_root, path ?? ""));
            if (!full.StartsWith(_root.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar))
                throw new UserError($"{ReportName} lists a file outside its folder: {path}");
            return path;
        }

        /// <summary>
        /// Make the folder match this export. Everything that can be checked is, before
        /// the first change; files that stay the same aren't rewritten.
        /// </summary>
        public void Update(Export export)
        {
            foreach (var path in export.Files.Keys) Check(path);
            var gone = _written.Where(p => !export.Files.Keys.Contains(p, StringComparer.OrdinalIgnoreCase)).ToList();

            Directory.CreateDirectory(_root);
            // Until the end the report also lists what is still to be deleted, so that a
            // run after an interrupted one knows every file that is ours.
            var both = new XElement(export.Report);
            both.Add(gone.Select(p => new XElement("File", new XAttribute("path", p))));
            Save(both);
            foreach (var file in export.Files)
            {
                var target = FullPath(file.Key);
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                if (!File.Exists(target) || !File.ReadAllBytes(target).SequenceEqual(File.ReadAllBytes(file.Value)))
                    File.Copy(file.Value, target, overwrite: true);
            }
            foreach (var path in gone)
            {
                File.Delete(FullPath(path));
                DeleteEmptyFolders(Path.GetDirectoryName(FullPath(path)));
            }
            Save(export.Report);
        }

        private string FullPath(string path) => Path.Combine(_root, path.Replace('/', Path.DirectorySeparatorChar));

        private void Check(string path)
        {
            var target = FullPath(path);
            // Windows' limits for a file and for a folder.
            if (Path.DirectorySeparatorChar == '\\' && (target.Length >= 260 || Path.GetDirectoryName(target).Length >= 248))
                throw new UserError($"{target}: this path is too long for Windows. Use an output folder with a shorter path");
            if (File.Exists(target) && !_written.Contains(path))
                throw new UserError($"{target} is in the way: an earlier run didn't write it. Move it, or export to a new folder");
        }

        private void Save(XElement report)
        {
            var settings = new XmlWriterSettings { Indent = true, NewLineChars = "\n", Encoding = new UTF8Encoding(false) };
            using (var writer = XmlWriter.Create(Path.Combine(_root, ReportName), settings)) report.Save(writer);
        }

        /// <summary>This folder and the ones around it, as far as they are empty.</summary>
        private void DeleteEmptyFolders(string folder)
        {
            for (; folder.Length > _root.Length && Directory.Exists(folder); folder = Path.GetDirectoryName(folder))
            {
                if (Directory.EnumerateFileSystemEntries(folder).Any()) return;
                Directory.Delete(folder);
            }
        }
    }
}
