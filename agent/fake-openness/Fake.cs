// A stand-in for the part of TIA Portal Openness that tia-export calls. Names,
// return types and explicit interface members follow the real API; behaviour is
// what Siemens' manual and other Openness tools describe. It proves tia-export's
// own logic, not that TIA behaves this way: that takes a run on a PC with TIA.
//
// A fake project is a folder with System/, Line.ap20 (XML naming the devices and
// any odd objects) and src/<PLC>/<Program blocks|...>/**.xml (what Export writes).
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Xml.Linq;
using Siemens.Engineering.Compiler;
using Siemens.Engineering.HW;
using Siemens.Engineering.HW.Features;
using Siemens.Engineering.SW;
using Siemens.Engineering.SW.Blocks;
using Siemens.Engineering.SW.Tags;
using Siemens.Engineering.SW.TechnologicalObjects;
using Siemens.Engineering.SW.Types;
using Siemens.Engineering.SW.Units;

namespace Siemens.Engineering
{
    public interface IEngineeringService { }
    public interface IEngineeringServiceProvider { T GetService<T>() where T : class, IEngineeringService; }
    [Flags] public enum ExportOptions { None = 0, WithDefaults = 1, WithReadOnly = 2 }
    public enum TiaPortalMode { WithoutUserInterface = 0, WithUserInterface = 1 }
    public class EngineeringException : Exception { public EngineeringException(string m) : base(m) { } }
    public class EngineeringSecurityException : EngineeringException { public EngineeringSecurityException(string m) : base(m) { } }
    public class NonRecoverableException : Exception { public NonRecoverableException(string m) : base(m) { } }

    public sealed class TiaPortal : IDisposable
    {
        public TiaPortal(TiaPortalMode mode)
        {
            if (Environment.GetEnvironmentVariable("FAKE_TIA") == "no-access")
                throw new EngineeringSecurityException("User is not a member of the group.");
            Projects = new ProjectComposition();
        }
        public ProjectComposition Projects { get; }
        public void Dispose() { }
    }

    public sealed class ProjectComposition
    {
        public Project Open(FileInfo path) => Load(path, 20);
        public Project OpenWithUpgrade(FileInfo path) => Load(path, null);
        public Project Retrieve(FileInfo sourcePath, DirectoryInfo targetDirectory) => Load(Unpack(sourcePath, targetDirectory), 20);
        public Project RetrieveWithUpgrade(FileInfo sourcePath, DirectoryInfo targetDirectory) => Load(Unpack(sourcePath, targetDirectory), null);

        private static FileInfo Unpack(FileInfo zap, DirectoryInfo target)
        {
            ZipFile.ExtractToDirectory(zap.FullName, target.FullName);
            return target.GetFiles("*.ap*", SearchOption.AllDirectories).Single();
        }

        private static Project Load(FileInfo path, int? version)
        {
            if (version != null && path.Extension != ".ap" + version)
                throw new EngineeringException("The project was saved with another version and must be upgraded.");
            var spec = XDocument.Load(path.FullName).Root;
            if ((string)spec.Attribute("login") == "true") throw new EngineeringException("Authentication required.");
            File.WriteAllText(Path.Combine(path.DirectoryName, "opened"), ""); // TIA writes beside an open project
            return new Project(spec, new DirectoryInfo(Path.Combine(path.DirectoryName, "src")));
        }
    }

    public sealed class Project
    {
        internal Project(XElement spec, DirectoryInfo source)
        {
            Devices = spec.Elements("Device").Select(d => new Device(d, source)).ToList();
            DeviceGroups = spec.Elements("Group").Select(g => new DeviceUserGroup(g, source)).ToList();
            UngroupedDevicesGroup = new DeviceSystemGroup(spec.Element("Ungrouped"), source);
        }
        public IEnumerable<Device> Devices { get; }
        public IEnumerable<DeviceUserGroup> DeviceGroups { get; }
        public DeviceSystemGroup UngroupedDevicesGroup { get; }
        public void Save() => throw new InvalidOperationException("tia-export must never save");
        public void Close() { }
    }
}

namespace Siemens.Engineering.HW
{
    public abstract class Software { public string Name { get; internal set; } }
    public sealed class HmiTarget : Software { }

    public class DeviceSystemGroup
    {
        internal DeviceSystemGroup(XElement spec, DirectoryInfo source) =>
            Devices = (spec?.Elements("Device") ?? new XElement[0]).Select(d => new Device(d, source)).ToList();
        public IEnumerable<Device> Devices { get; }
    }

    public sealed class DeviceUserGroup : DeviceSystemGroup
    {
        internal DeviceUserGroup(XElement spec, DirectoryInfo source) : base(spec, source) =>
            Groups = spec.Elements("Group").Select(g => new DeviceUserGroup(g, source)).ToList();
        public IEnumerable<DeviceUserGroup> Groups { get; }
    }

    public abstract class HardwareObject : IEngineeringServiceProvider
    {
        private readonly Software _software;
        internal HardwareObject(XElement spec, DirectoryInfo source)
        {
            Name = (string)spec.Attribute("name");
            TypeIdentifier = (string)spec.Attribute("type");
            DeviceItems = spec.Elements("Item").Select(i => new DeviceItem(i, source)).ToList();
            if (spec.Attribute("plc") != null)
                _software = new PlcSoftware(spec, new DirectoryInfo(Path.Combine(source.FullName, (string)spec.Attribute("plc"))));
            if (spec.Attribute("hmi") != null) _software = new HmiTarget { Name = (string)spec.Attribute("hmi") };
        }
        public string Name { get; }
        public string TypeIdentifier { get; }
        public IEnumerable<DeviceItem> DeviceItems { get; }
        public T GetService<T>() where T : class, IEngineeringService =>
            _software != null && typeof(T) == typeof(SoftwareContainer) ? new SoftwareContainer(_software) as T : null;
    }
    public sealed class Device : HardwareObject { internal Device(XElement s, DirectoryInfo d) : base(s, d) { } }
    public sealed class DeviceItem : HardwareObject { internal DeviceItem(XElement s, DirectoryInfo d) : base(s, d) { } }
}

namespace Siemens.Engineering.HW.Features
{
    public sealed class SoftwareContainer : IEngineeringService
    {
        internal SoftwareContainer(Software software) => Software = software;
        public Software Software { get; }
    }
}

namespace Siemens.Engineering.Compiler
{
    public interface ICompilable : IEngineeringService { CompilerResult Compile(); }
    public sealed class CompilerResult { public int ErrorCount => 0; }
}

namespace Siemens.Engineering.SW
{
    /// <summary>Oddities of single objects, from the project file: &lt;Object name=".." protected=".."/&gt;</summary>
    internal sealed class Oddities
    {
        private readonly Dictionary<string, XElement> _specs;
        public bool Compiled;
        public Oddities(XElement plc) => _specs = plc.Elements("Object").ToDictionary(o => (string)o.Attribute("name"));
        public string Of(string name, string what) => _specs.TryGetValue(name, out var o) ? (string)o.Attribute(what) : null;
    }

    public sealed class PlcSoftware : Software, IEngineeringServiceProvider
    {
        private readonly DirectoryInfo _source;
        private readonly Oddities _odd;
        internal PlcSoftware(XElement spec, DirectoryInfo source)
        {
            Name = (string)spec.Attribute("plc");
            _source = source;
            _odd = new Oddities(spec);
        }
        public PlcBlockSystemGroup BlockGroup => new PlcBlockSystemGroup(Disk.Sub(_source, "Program blocks"), _odd);
        public PlcTypeSystemGroup TypeGroup => new PlcTypeSystemGroup(Disk.Sub(_source, "PLC data types"), _odd);
        public PlcTagTableSystemGroup TagTableGroup => new PlcTagTableSystemGroup(Disk.Sub(_source, "PLC tags"), _odd);
        public TechnologicalInstanceDBGroup TechnologicalObjectGroup => new TechnologicalInstanceDBGroup(Disk.Sub(_source, "Technology objects"), _odd);
        T IEngineeringServiceProvider.GetService<T>()
        {
            if (typeof(T) == typeof(ICompilable)) return new Compilation(_odd) as T;
            return typeof(T) == typeof(PlcUnitProvider) ? new PlcUnitProvider(_source, _odd) as T : null;
        }
        private sealed class Compilation : ICompilable
        {
            private readonly Oddities _odd;
            public Compilation(Oddities odd) => _odd = odd;
            CompilerResult ICompilable.Compile() { _odd.Compiled = true; return new CompilerResult(); }
        }
    }

    public sealed class FingerprintProvider : IEngineeringService
    {
        private readonly string _value;
        internal FingerprintProvider(string value) => _value = value;
        public IList<Fingerprint> GetFingerprints() => _value == null
            ? throw new EngineeringException("The object is not compiled.")
            : new[] { new Fingerprint(FingerprintId.Interface, "same"), new Fingerprint(FingerprintId.Code, _value) };
    }
    public enum FingerprintId { Code, Interface }
    public sealed class Fingerprint
    {
        internal Fingerprint(FingerprintId id, string value) { Id = id; Value = value; }
        public FingerprintId Id { get; }
        public string Value { get; }
    }

    internal static class Disk
    {
        public static DirectoryInfo Sub(DirectoryInfo folder, string name) => new DirectoryInfo(Path.Combine(folder.FullName, name));
        public static IEnumerable<FileInfo> Files(DirectoryInfo folder) =>
            folder.Exists ? folder.GetFiles("*.xml").OrderBy(f => f.Name, StringComparer.Ordinal) : Enumerable.Empty<FileInfo>();
        public static IEnumerable<DirectoryInfo> Folders(DirectoryInfo folder) =>
            folder.Exists ? folder.GetDirectories().OrderBy(f => f.Name, StringComparer.Ordinal) : Enumerable.Empty<DirectoryInfo>();
        // A zip can't hold every name TIA allows, so the test files write %2F for a slash.
        public static string Name(FileSystemInfo f) => Uri.UnescapeDataString(f is FileInfo ? Path.GetFileNameWithoutExtension(f.Name) : f.Name);
        public static void Export(FileInfo from, FileInfo to)
        {
            if (to.Exists) throw new EngineeringException("The file exists already.");
            File.WriteAllText(to.FullName, File.ReadAllText(from.FullName).Replace("<DocumentInfo>",
                $"<DocumentInfo>\r\n    <Created>{DateTime.UtcNow.Ticks}</Created>"));
        }
    }
}

namespace Siemens.Engineering.SW.Blocks
{
    public class PlcBlock : IEngineeringServiceProvider
    {
        private readonly FileInfo _file;
        private readonly Oddities _odd;
        internal PlcBlock(FileInfo file, Oddities odd) { _file = file; _odd = odd; Name = Disk.Name(file); }
        public string Name { get; }
        public bool IsKnowHowProtected => _odd.Of(Name, "protected") != null;
        public bool IsConsistent => _odd.Compiled || _odd.Of(Name, "consistent") != "false";
        public DateTime ModifiedDate => DateTime.Parse(_odd.Of(Name, "modified") ?? "2026-01-01T00:00:00");
        public void Export(FileInfo path, ExportOptions exportOptions)
        {
            if (_odd.Of(Name, "crash") != null) throw new NonRecoverableException("TIA Portal has stopped.");
            if (_odd.Of(Name, "broken") != null) throw new IOException("There is not enough space on the disk.");
            if (_odd.Of(Name, "protected") == "refused") throw new EngineeringException("Protected.");
            if (_odd.Of(Name, "refused") != null) throw new EngineeringException("Not supported.");
            if (!IsConsistent) throw new EngineeringException("Inconsistent blocks cannot be exported.");
            Disk.Export(_file, path);
        }
        T IEngineeringServiceProvider.GetService<T>() =>
            typeof(T) == typeof(FingerprintProvider) ? new FingerprintProvider(_odd.Of(Name, "fingerprint")) as T : null;
    }
    public sealed class FB : PlcBlock { internal FB(FileInfo f, Oddities o) : base(f, o) { } }

    public class PlcBlockGroup
    {
        private readonly DirectoryInfo _folder;
        private readonly Oddities _odd;
        internal PlcBlockGroup(DirectoryInfo folder, Oddities odd) { _folder = folder; _odd = odd; }
        public string Name => Disk.Name(_folder);
        public IEnumerable<PlcBlock> Blocks => Disk.Files(_folder).Select(f => new FB(f, _odd));
        public IEnumerable<PlcBlockUserGroup> Groups => Disk.Folders(_folder).Select(d => new PlcBlockUserGroup(d, _odd));
    }
    public sealed class PlcBlockSystemGroup : PlcBlockGroup { internal PlcBlockSystemGroup(DirectoryInfo d, Oddities o) : base(d, o) { } }
    public sealed class PlcBlockUserGroup : PlcBlockGroup
    {
        internal PlcBlockUserGroup(DirectoryInfo d, Oddities o) : base(d, o) { }
        public new string Name => base.Name;
    }
}

namespace Siemens.Engineering.SW.Types
{
    public class PlcType
    {
        private readonly PlcBlock _inner;
        internal PlcType(FileInfo file, Oddities odd) => _inner = new PlcBlock(file, odd);
        public string Name => _inner.Name;
        public bool IsKnowHowProtected => _inner.IsKnowHowProtected;
        public bool IsConsistent => _inner.IsConsistent;
        public DateTime ModifiedDate => _inner.ModifiedDate;
        public void Export(FileInfo path, ExportOptions exportOptions) => _inner.Export(path, exportOptions);
    }
    public class PlcTypeGroup
    {
        private readonly DirectoryInfo _folder;
        private readonly Oddities _odd;
        internal PlcTypeGroup(DirectoryInfo folder, Oddities odd) { _folder = folder; _odd = odd; }
        public string Name => Disk.Name(_folder);
        public IEnumerable<PlcType> Types => Disk.Files(_folder).Select(f => new PlcType(f, _odd));
        public IEnumerable<PlcTypeGroup> Groups => Disk.Folders(_folder).Select(d => new PlcTypeGroup(d, _odd));
    }
    public sealed class PlcTypeSystemGroup : PlcTypeGroup { internal PlcTypeSystemGroup(DirectoryInfo d, Oddities o) : base(d, o) { } }
}

namespace Siemens.Engineering.SW.Tags
{
    public sealed class PlcTagTable
    {
        private readonly FileInfo _file;
        private readonly Oddities _odd;
        internal PlcTagTable(FileInfo file, Oddities odd) { _file = file; _odd = odd; }
        public string Name => Disk.Name(_file);
        public DateTime ModifiedTimeStamp => DateTime.Parse(_odd.Of(Name, "modified") ?? "2026-01-01T00:00:00");
        public void Export(FileInfo path, ExportOptions exportOptions)
        {
            if (_odd.Of(Name, "refused") != null) throw new EngineeringException("Not supported.");
            Disk.Export(_file, path);
        }
    }
    public class PlcTagTableGroup
    {
        private readonly DirectoryInfo _folder;
        private readonly Oddities _odd;
        internal PlcTagTableGroup(DirectoryInfo folder, Oddities odd) { _folder = folder; _odd = odd; }
        public string Name => Disk.Name(_folder);
        public IEnumerable<PlcTagTable> TagTables => Disk.Files(_folder).Select(f => new PlcTagTable(f, _odd));
        public IEnumerable<PlcTagTableGroup> Groups => Disk.Folders(_folder).Select(d => new PlcTagTableGroup(d, _odd));
    }
    public sealed class PlcTagTableSystemGroup : PlcTagTableGroup { internal PlcTagTableSystemGroup(DirectoryInfo d, Oddities o) : base(d, o) { } }
}

namespace Siemens.Engineering.SW.TechnologicalObjects
{
    public sealed class TechnologicalInstanceDB : PlcBlock { internal TechnologicalInstanceDB(FileInfo f, Oddities o) : base(f, o) { } }
    public sealed class TechnologicalInstanceDBGroup
    {
        private readonly DirectoryInfo _folder;
        private readonly Oddities _odd;
        internal TechnologicalInstanceDBGroup(DirectoryInfo folder, Oddities odd) { _folder = folder; _odd = odd; }
        public string Name => Disk.Name(_folder);
        public IEnumerable<TechnologicalInstanceDB> TechnologicalObjects => Disk.Files(_folder).Select(f => new TechnologicalInstanceDB(f, _odd));
        public IEnumerable<TechnologicalInstanceDBGroup> Groups => Disk.Folders(_folder).Select(d => new TechnologicalInstanceDBGroup(d, _odd));
    }
}

namespace Siemens.Engineering.SW.Units
{
    public abstract class PlcUnitBase
    {
        private readonly DirectoryInfo _folder;
        private readonly Oddities _odd;
        internal PlcUnitBase(DirectoryInfo folder, Oddities odd) { _folder = folder; _odd = odd; }
        public string Name => Disk.Name(_folder);
        public PlcBlockSystemGroup BlockGroup => new PlcBlockSystemGroup(Disk.Sub(_folder, "Program blocks"), _odd);
        public PlcTypeSystemGroup TypeGroup => new PlcTypeSystemGroup(Disk.Sub(_folder, "PLC data types"), _odd);
        public PlcTagTableSystemGroup TagTableGroup => new PlcTagTableSystemGroup(Disk.Sub(_folder, "PLC tags"), _odd);
    }
    public sealed class PlcUnit : PlcUnitBase { internal PlcUnit(DirectoryInfo d, Oddities o) : base(d, o) { } }
    public sealed class PlcSafetyUnit : PlcUnitBase { internal PlcSafetyUnit(DirectoryInfo d, Oddities o) : base(d, o) { } }
    public sealed class PlcUnitProvider : IEngineeringService
    {
        internal PlcUnitProvider(DirectoryInfo plc, Oddities odd) => UnitGroup = new PlcUnitSystemGroup(Disk.Sub(plc, "Software units"), odd);
        public PlcUnitSystemGroup UnitGroup { get; }
    }
    public sealed class PlcUnitSystemGroup
    {
        private readonly DirectoryInfo _folder;
        private readonly Oddities _odd;
        internal PlcUnitSystemGroup(DirectoryInfo folder, Oddities odd) { _folder = folder; _odd = odd; }
        public IEnumerable<PlcUnit> Units => Disk.Folders(_folder).Where(d => d.Name != "Safety").Select(d => new PlcUnit(d, _odd));
        public IEnumerable<PlcSafetyUnit> SafetyUnits => Disk.Folders(_folder).Where(d => d.Name == "Safety").Select(d => new PlcSafetyUnit(d, _odd));
    }
}
