// Writes catalog.json: everything the plugin needs to draw a wheel without starting the engine.
//
//   formats   what Filee reads and writes, with the extensions that identify each
//   presets   the conversions a wheel slice can run (groups, interactive tools and translation left out)
//   wheels    Filee's default wheel per file type, front and back, groups opened into their members
//   presets   ... each with "uses": the formats it applies to, keyed by what they need: "" nothing extra, else the
//             optional tools ("a|b" either is enough, "a+b" both are needed)
//   tools     the ids of the optional tools those keys name
//
// Which formats a preset applies to follows Filee's own rules (PresetAvailability in the desktop app, which this build
// leaves out), worked out from the converters themselves, not from what happens to be installed on the build machine,
// so the same source always gives the same catalogue.

using System.Reflection;
using System.Text.Json;
using Filee.Core.Conversion;
using Filee.Core.Formats;
using Filee.Core.Localization;
using Filee.Core.Presets;
using Filee.Core.Settings;
using Filee.Engines;
using Filee.Engines.Infrastructure;

if (args.Length != 2)
{
    Console.Error.WriteLine("usage: omafilee-catalog <engine id> <output file>");
    return 2;
}

var scratch = Directory.CreateTempSubdirectory("omafilee-catalog-");
try
{
    // Never loaded from disk: a new store holds Filee's built-in presets and wheels.
    var store = new UserDataStore(scratch.FullName);
    var texts = new EnglishTexts();
    var catalog = new ConverterCatalog(EngineRegistry.CreateAll(new EngineEnvironment(scratch.FullName)));
    var needs = new Needs(catalog);

    // Translating needs a language model the user runs themselves (Ollama): not a one-drop conversion.
    var conversions = store.Presets.Where(p => !p.IsGroup && !p.IsTool && !p.Translate.Enabled).ToList();
    var conversionIds = conversions.Select(p => p.Id).ToHashSet();
    var groups = store.Presets.Where(p => p.IsGroup).ToDictionary(p => p.Id, p => p.SubPresetIds);
    var formats = FormatRegistry.Known.Where(f => f.Id != FormatRegistry.Folder).ToList();

    // A wheel face as slices: a group becomes its members, a tool or an unknown id is dropped.
    List<string> Slices(IEnumerable<string>? ids) => (ids ?? [])
        .SelectMany(id => groups.TryGetValue(id, out var members) ? members : [id])
        .Where(conversionIds.Contains).Distinct().ToList();

    using var stream = File.Create(args[1]);
    using (var json = new Utf8JsonWriter(stream))
    {
        json.WriteStartObject();
        json.WriteNumber("schema", 2);
        json.WriteString("engine", args[0]);

        json.WriteStartArray("formats");
        foreach (var format in formats)
        {
            json.WriteStartObject();
            json.WriteString("id", format.Id);
            json.WriteString("name", format.DisplayName);
            json.WriteString("category", format.Category.ToString().ToLowerInvariant());
            WriteStrings(json, "extensions", format.Extensions.Where(e => e.Length > 0));
            json.WriteEndObject();
        }
        json.WriteEndArray();

        json.WriteStartArray("presets");
        foreach (var preset in conversions)
        {
            json.WriteStartObject();
            json.WriteString("id", preset.Id);
            json.WriteString("name", texts.DisplayName(preset));
            json.WriteString("target", preset.TargetFormat);
            // Packs the files as they are, whatever they are: no route from their format to look up.
            if (preset.PacksIntoOneArchive)
                json.WriteBoolean("any", true);
            else
            {
                json.WriteStartObject("uses");
                var byNeed = formats.Select(f => (f.Id, Need: needs.Of(planner => Applicability.Applies(preset, f, planner, catalog))))
                    .Where(f => f.Need is not null)
                    .GroupBy(f => f.Need!, f => f.Id);
                foreach (var group in byNeed.OrderBy(g => g.Key, StringComparer.Ordinal))
                    WriteStrings(json, group.Key, group);
                json.WriteEndObject();
            }
            json.WriteEndObject();
        }
        json.WriteEndArray();

        json.WriteStartArray("wheels");
        foreach (var profile in store.Profiles)
        {
            var front = Slices(profile.PresetIds);
            json.WriteStartObject();
            json.WriteString("id", profile.Id);
            json.WriteString("name", texts.DisplayName(profile));
            WriteStrings(json, "extensions", profile.Extensions);
            json.WriteBoolean("mixed", profile.IsFallback);
            WriteStrings(json, "front", front);
            WriteStrings(json, "back", Slices(profile.BackPresetIds).Except(front));
            json.WriteEndObject();
        }
        json.WriteEndArray();

        WriteStrings(json, "tools", EngineDownloads.Packages.Select(p => p.Id));
        json.WriteEndObject();
    }
    return 0;
}
finally
{
    scratch.Delete(recursive: true);
}

static void WriteStrings(Utf8JsonWriter json, string name, IEnumerable<string> values)
{
    json.WriteStartArray(name);
    foreach (var value in values)
        json.WriteStringValue(value);
    json.WriteEndArray();
}

/// <summary>
/// What something needs beyond the engine itself, given a test that takes a route planner. Planners are built from
/// converter lists, never from the availability of tools on this machine.
/// </summary>
internal sealed class Needs
{
    /// <summary>The key of what needs nothing extra.</summary>
    public const string BuiltIn = "";

    private readonly List<IConverter> _usable;
    private readonly RoutePlanner _builtIn;
    private readonly RoutePlanner _everything;
    private readonly List<(string Package, RoutePlanner Planner)> _withOne = [];
    private readonly Dictionary<string, string> _packageOf = [];

    public Needs(ConverterCatalog catalog)
    {
        foreach (var package in EngineDownloads.Packages)
            foreach (var converter in package.ConverterIds)
                _packageOf[converter] = package.Id;

        // A converter for another operating system can never run here, whatever is installed.
        var usable = _usable = catalog.All.Where(c => catalog.StatusOf(c).ReasonKey != "engine.reason.unsupported_platform").ToList();
        var builtIn = usable.Where(c => !_packageOf.ContainsKey(c.Id)).ToList();
        _builtIn = new RoutePlanner(builtIn);
        _everything = new RoutePlanner(usable);
        foreach (var package in EngineDownloads.Packages)
            _withOne.Add((package.Id, new RoutePlanner(builtIn.Concat(usable.Where(c => _packageOf.GetValueOrDefault(c.Id) == package.Id)))));
    }

    /// <summary>
    /// Null when <paramref name="possible"/> fails even with every tool; <see cref="BuiltIn"/> when it passes with
    /// none; else the tools: "a|b" when either is enough, "a+b" when it takes them together.
    /// </summary>
    public string? Of(Func<RoutePlanner, bool> possible)
    {
        if (possible(_builtIn))
            return BuiltIn;
        var enough = _withOne.Where(p => possible(p.Planner)).Select(p => p.Package).ToList();
        if (enough.Count > 0)
            return string.Join('|', enough);
        if (!possible(_everything))
            return null;
        // Only together: name the smallest set of tools that still works, dropping one at a time.
        var tools = _packageOf.Values.Distinct().Order(StringComparer.Ordinal).ToList();
        foreach (var tool in tools.ToList())
        {
            var without = tools.Where(t => t != tool).ToList();
            if (possible(new RoutePlanner(_usable.Where(c => !_packageOf.TryGetValue(c.Id, out var p) || without.Contains(p)))))
                tools = without;
        }
        return string.Join('+', tools);
    }
}

/// <summary>
/// Whether a conversion preset applies to one source format: Filee's PresetAvailability.Evaluate (Filee.App, at the
/// pinned commit) for a single non-tool preset and a single format, which is what a ring slice needs.
/// </summary>
internal static class Applicability
{
    // Filee.Engines.Magick.ImageEncoder.HoldsAlpha is internal; asked by reflection so it stays Filee's own list.
    private static readonly Func<string, bool> HoldsAlpha = typeof(EngineRegistry).Assembly
        .GetType("Filee.Engines.Magick.ImageEncoder", throwOnError: true)!
        .GetMethod("HoldsAlpha", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static)!
        .CreateDelegate<Func<string, bool>>();

    public static bool Applies(Preset preset, FileFormat format, RoutePlanner planner, ConverterCatalog catalog)
    {
        var category = format.Category;
        if (preset.TargetFormat == BuiltInData.SameAsSource && preset.Image.EditsPicture && category != FormatCategory.Image)
            return false;
        if (preset.CropsVideo && category != FormatCategory.Video)
            return false;
        if (preset.Image.TrimTransparent && !HoldsAlpha(preset.TargetFormat == BuiltInData.SameAsSource ? format.Id : preset.TargetFormat))
            return false;
        if (preset.JoinsImages)
        {
            if (catalog.All.OfType<IImageJoiner>().FirstOrDefault() is not { } joiner
                || preset.TargetFormat != BuiltInData.SameAsSource && !joiner.CanWrite(preset.TargetFormat))
                return false;
            return category is FormatCategory.Image or FormatCategory.Vector
                && (joiner.CanRead(format.Id) || planner.CanConvert(format.Id, "png"));
        }
        // Captions are Whisper's, which Filee runs on Windows only.
        if (preset.CaptionsVideo(format.Id))
            return false;
        if (preset.JoinsIntoOneMedia)
        {
            var target = preset.TargetFormat;
            return preset.Media.Slideshow
                ? category is FormatCategory.Image or FormatCategory.Vector
                  && (format.Id == "png" || planner.CanConvert(format.Id, "png")) && planner.CanConvert("png", target)
                : (category == FormatCategory.Video || category == FormatCategory.Audio && target == "m4a")
                  && planner.CanConvert(format.Id, target);
        }
        // PDF/A of a PDF is Ghostscript's; without it the PDF would only be copied.
        if (preset.TargetFormat == "pdf" && preset.Document.PdfA && format.Id == "pdf" && !planner.Includes("ghostscript"))
            return false;

        var to = preset.TargetFormat != BuiltInData.SameAsSource ? preset.TargetFormat
            : preset.CropsVideo ? VideoCrop.TargetFor(format.Id) : format.Id;
        var turns = preset.Image.TurnsOrMirrors;
        var ocr = preset.RecognizesTextOf(format.Id);
        if (preset.Pdf.MergeIntoSingle && preset.TargetFormat == "pdf" && format.Id == "pdf" && !turns && !ocr)
            return true; // merged as it is
        var route = planner.Plan(format.Id, to, preset.SavesFramesOf(format.Id), motionPhoto: preset.ExtractsMotionOf(format.Id),
            livePhoto: preset.MakesLivePhotoOf(format.Id), ocr: ocr, translate: preset.TranslatesDocument(format.Id));
        // Rotate and flip only count when an engine on the route turns the picture (not a PDF copied as it is).
        return route is not null && (!turns || route.FirstTransformStep() >= 0);
    }
}

/// <summary>English texts from Filee's translation file, as Filee's own command line reads them.</summary>
internal sealed class EnglishTexts : ILocalizer
{
    private readonly Dictionary<string, string> _texts;

    public EnglishTexts()
    {
        using var stream = typeof(EnglishTexts).Assembly.GetManifestResourceStream("en.json")
                           ?? throw new InvalidOperationException("Embedded en.json is missing.");
        using var json = JsonDocument.Parse(stream);
        _texts = json.RootElement.EnumerateObject()
            .Where(p => p.Value.ValueKind == JsonValueKind.String)
            .ToDictionary(p => p.Name, p => p.Value.GetString()!);
    }

    public string Language => "en";

    public string this[string key] => _texts.GetValueOrDefault(key, key);

    public string Format(string key, params object[] args) => string.Format(System.Globalization.CultureInfo.InvariantCulture, this[key], args);

    public event EventHandler? LanguageChanged { add { } remove { } }
}
