//! Optional English display font for the JP client.
//!
//! The bundled font becomes a dynamic TextMeshPro font asset. In the game's Japanese font
//! assets the Latin entries of the character table are pointed at that asset's characters,
//! so TextMeshPro draws them as fallback glyphs and keeps each label's material settings.
//! Everything is found by name through the IL2CPP runtime; if any step is missing the
//! game's fonts are left untouched. Progress is written to english-font.log.
//!
//! The entries are replaced, not removed: game code asks a font directly whether it has a
//! character (the key-prompt badges do), and a font with no Latin entries drew them blank.
//!
//! Labels of Unity's older text component (UnityEngine.UI.Text, which the game's LText and
//! LRichText extend: notices, some toggles) draw from a dynamic Font, which Unity builds only
//! from fonts installed in Windows; a Font made from the bundled file draws nothing. While
//! English is shown such a label is given a Windows font of the bundled font's kind (a serif
//! or a sans), with a Japanese Windows font after it for characters that one lacks. In
//! Japanese it gets back the font it had.
const std = @import("std");
const winapi = @import("winapi.zig");

pub const Font = @import("display_options.zig").Font;
var font_data: []const u8 = @embedFile("english-font");

pub fn select(font: Font) void {
    font_data = switch (font) {
        .default => @embedFile("english-font"),
        .CrimsonPro => @embedFile("english-font-CrimsonPro"),
        .Alegreya => @embedFile("english-font-Alegreya"),
        .Lora => @embedFile("english-font-Lora"),
        .Fraunces => @embedFile("english-font-Fraunces"),
        .AlegreyaSans => @embedFile("english-font-AlegreyaSans"),
        .YsabeauOffice => @embedFile("english-font-YsabeauOffice"),
        .ProzaLibre => @embedFile("english-font-ProzaLibre"),
        .SourceSans3 => @embedFile("english-font-SourceSans3"),
        .Cabin => @embedFile("english-font-Cabin"),
    };
    sans = switch (font) {
        .AlegreyaSans, .YsabeauOffice, .ProzaLibre, .SourceSans3, .Cabin => true,
        .default, .CrimsonPro, .Alegreya, .Lora, .Fraunces => false,
    };
}
/// Whether the chosen font is a sans serif; older text labels then get a Windows sans.
/// The build's own font (`default`) is taken to be a serif.
var sans = false;

/// A font installed in Windows, drawn in place of the bundled one: its file, and for the
/// older text labels the names it may go by, likeliest first. Unity lists installed fonts
/// under names of its own, which are not always the ones Windows shows ("Segoe UI Variable
/// Text" is "Segoe UI Variable" to it). All empty when the bundled font is drawn.
var windows_path: [600:0]u16 = undefined;
var windows_path_len: usize = 0;
const WindowsName = struct { units: [96]u16 = undefined, len: usize = 0 };
var windows_names: [6]WindowsName = @splat(.{});
var windows_name_count: usize = 0;
/// A listed font taken as the nearest to the chosen one, when none of its names is listed.
var nearest_name: [96]u16 = undefined;

/// Draws English text with a font installed in Windows: `file` is the font's file and
/// `names` the names it may go by, likeliest first with `|` between them, both UTF-8. Empty
/// `file` keeps the bundled font, which is also drawn if the file turns out not to be
/// usable. Call before the first text is shown.
pub fn useWindowsFont(file: []const u8, names: []const u8) void {
    windows_path_len = 0;
    windows_name_count = 0;
    // UTF-16 never needs more units than UTF-8 needs bytes.
    if (file.len == 0 or file.len >= windows_path.len) return;
    const path_len = std.unicode.utf8ToUtf16Le(&windows_path, file) catch return;
    windows_path[path_len] = 0;
    windows_path_len = path_len;
    var parts = std.mem.splitScalar(u8, names, '|');
    while (parts.next()) |raw| {
        const name = std.mem.trim(u8, raw, " \t");
        if (name.len == 0 or windows_name_count == windows_names.len) continue;
        const entry = &windows_names[windows_name_count];
        if (name.len > entry.units.len) continue;
        entry.len = std.unicode.utf8ToUtf16Le(&entry.units, name) catch continue;
        windows_name_count += 1;
    }
}
const font_file_name = std.unicode.utf8ToUtf16LeStringLiteral("azur-en-patch-font.ttf");
const log_file_name = std.unicode.utf8ToUtf16LeStringLiteral("english-font.log");

extern "c" fn _wfopen([*:0]const u16, [*:0]const u16) ?*anyopaque;
extern "c" fn fwrite([*]const u8, usize, usize, *anyopaque) usize;
extern "c" fn fclose(*anyopaque) i32;
extern "kernel32" fn GetModuleFileNameW(?*anyopaque, [*]u16, u32) callconv(.winapi) u32;

const Ptr = *anyopaque;
const Params = ?[*]const ?*const anyopaque;

var domain_get: *const fn () callconv(.c) ?Ptr = undefined;
var domain_get_assemblies: *const fn (Ptr, *usize) callconv(.c) ?[*]const Ptr = undefined;
var assembly_get_image: *const fn (Ptr) callconv(.c) ?Ptr = undefined;
var class_from_name: *const fn (Ptr, [*:0]const u8, [*:0]const u8) callconv(.c) ?Ptr = undefined;
var class_get_method_from_name: *const fn (Ptr, [*:0]const u8, i32) callconv(.c) ?Ptr = undefined;
var class_get_methods: *const fn (Ptr, *?Ptr) callconv(.c) ?Ptr = undefined;
var class_get_name: *const fn (Ptr) callconv(.c) [*:0]const u8 = undefined;
var class_get_namespace: *const fn (Ptr) callconv(.c) [*:0]const u8 = undefined;
var class_get_parent: *const fn (Ptr) callconv(.c) ?Ptr = undefined;
var class_is_subclass_of: *const fn (Ptr, Ptr, bool) callconv(.c) bool = undefined;
var method_get_name: *const fn (Ptr) callconv(.c) [*:0]const u8 = undefined;
var method_get_param_count: *const fn (Ptr) callconv(.c) u32 = undefined;
var runtime_invoke: *const fn (Ptr, ?Ptr, Params, *?Ptr) callconv(.c) ?Ptr = undefined;
var object_new: *const fn (Ptr) callconv(.c) ?Ptr = undefined;
var object_get_class: *const fn (Ptr) callconv(.c) Ptr = undefined;
var object_unbox: *const fn (Ptr) callconv(.c) Ptr = undefined;
var string_new_utf16: *const fn ([*]const u16, i32) callconv(.c) ?Ptr = undefined;
var gchandle_new: *const fn (Ptr, bool) callconv(.c) u32 = undefined;
var method_get_param: *const fn (Ptr, u32) callconv(.c) ?Ptr = undefined;
var type_get_type: *const fn (Ptr) callconv(.c) i32 = undefined;
var array_new: *const fn (Ptr, usize) callconv(.c) ?Ptr = undefined;
var gc_wbarrier_set_field: *const fn (Ptr, *?Ptr, Ptr) callconv(.c) void = undefined;

const State = enum { off, pending, ready, failed };
var state: State = .off;
var busy = false;
var invoke_failed = false;

var font_path: [600]u16 = undefined;
var font_path_len: usize = 0;
var log_path: [600:0]u16 = undefined;

var text_class: Ptr = undefined;
var get_font: Ptr = undefined;
var get_lookup: Ptr = undefined;
var get_fallback: Ptr = undefined;
var get_name: ?Ptr = null;
var has_character: ?Ptr = null;
var get_population_mode: ?Ptr = null;
var english_characters: [0x5f + 0x60 + 6]?Ptr = undefined;
var english_asset: Ptr = undefined;

var legacy_class: ?Ptr = null; // UnityEngine.UI.Text
var legacy_get_font: Ptr = undefined;
var legacy_set_font: Ptr = undefined;
var english_font: ?Ptr = null;
/// The font each label had before it was given the English one. Open addressing by the
/// label's address; a full table overwrites, and a label not found gets `first_original`.
const Original = struct { label: usize = 0, font: ?Ptr = null };
var originals: [2048]Original = [_]Original{.{}} ** 2048;
var first_original: ?Ptr = null;
var legacy_logged: usize = 0;

var known_classes: [32]struct { class: Ptr, is_text: bool } = undefined;
var known_class_count: usize = 0;
var seen_assets: [128]Ptr = undefined;
var seen_asset_count: usize = 0;

/// Characters taken from the English font instead of the game's Japanese fonts.
fn replaced(index: usize) ?u32 {
    const extra = [_]u32{ 0x2013, 0x2014, 0x2018, 0x2019, 0x201c, 0x201d };
    if (index < 0x5f) return @intCast(0x20 + index);
    if (index < 0x5f + 0x60) return @intCast(0xa0 + index - 0x5f);
    if (index < 0x5f + 0x60 + extra.len) return extra[index - 0x5f - 0x60];
    return null;
}

pub fn log(comptime format: []const u8, args: anytype) void {
    var buffer: [512]u8 = undefined;
    const line = std.fmt.bufPrint(&buffer, format ++ "\r\n", args) catch return;
    const file = _wfopen(&log_path, std.unicode.utf8ToUtf16LeStringLiteral("ab")) orelse return;
    defer _ = fclose(file);
    _ = fwrite(line.ptr, 1, line.len, file);
}

/// Lossy ASCII copy of a managed string, for the log only.
fn ascii(string: ?Ptr, buffer: []u8) []const u8 {
    const object = string orelse return "(null)";
    const address = @intFromPtr(object);
    const length: usize = @intCast(@max(0, @as(*const i32, @ptrFromInt(address + 16)).*));
    const chars: [*]const u16 = @ptrFromInt(address + 20);
    const count = @min(length, buffer.len);
    for (0..count) |i| buffer[i] = if (chars[i] >= 0x20 and chars[i] < 0x7f) @intCast(chars[i]) else '?';
    return buffer[0..count];
}

fn invoke(method: Ptr, object: ?Ptr, params: Params) ?Ptr {
    var exception: ?Ptr = null;
    const result = runtime_invoke(method, object, params, &exception);
    invoke_failed = exception != null;
    if (exception) |thrown| {
        var buffer: [200]u8 = undefined;
        var message: []const u8 = "";
        if (class_get_method_from_name(object_get_class(thrown), "get_Message", 0)) |getter| {
            var nested: ?Ptr = null;
            message = ascii(runtime_invoke(getter, thrown, null, &nested), &buffer);
        }
        log("exception in {s}: {s}: {s}", .{ std.mem.span(method_get_name(method)), std.mem.span(class_get_name(object_get_class(thrown))), message });
        return null;
    }
    return result;
}

fn findClass(namespace: [*:0]const u8, name: [*:0]const u8) ?Ptr {
    const domain = domain_get() orelse return null;
    var count: usize = 0;
    const assemblies = domain_get_assemblies(domain, &count) orelse return null;
    for (assemblies[0..count]) |assembly| {
        const image = assembly_get_image(assembly) orelse continue;
        if (class_from_name(image, namespace, name)) |class| return class;
    }
    return null;
}

fn logMethods(class: Ptr) void {
    var iterator: ?Ptr = null;
    while (class_get_methods(class, &iterator)) |method|
        log("  has {s}.{s}/{d}", .{ std.mem.span(class_get_name(class)), std.mem.span(method_get_name(method)), method_get_param_count(method) });
}

fn requireClass(namespace: [*:0]const u8, name: [*:0]const u8) error{Missing}!Ptr {
    return findClass(namespace, name) orelse {
        log("missing class {s}.{s}", .{ std.mem.span(namespace), std.mem.span(name) });
        return error.Missing;
    };
}

fn requireMethod(class: Ptr, name: [*:0]const u8, param_count: i32) error{Missing}!Ptr {
    return class_get_method_from_name(class, name, param_count) orelse {
        log("missing method {s}.{s}/{d}", .{ std.mem.span(class_get_name(class)), std.mem.span(name), param_count });
        logMethods(class);
        return error.Missing;
    };
}

fn writeFontFile() void {
    var path: [601:0]u16 = undefined;
    @memcpy(path[0..font_path_len], font_path[0..font_path_len]);
    path[font_path_len] = 0;
    const file = _wfopen(&path, std.unicode.utf8ToUtf16LeStringLiteral("wb")) orelse {
        log("could not write the font file; using an existing copy if there is one", .{});
        return;
    };
    defer _ = fclose(file);
    _ = fwrite(font_data.ptr, 1, font_data.len, file);
}

fn setup() error{ Missing, Failed }!void {
    const asset_class = try requireClass("TMPro", "TMP_FontAsset");
    text_class = try requireClass("TMPro", "TMP_Text");
    const font_class = try requireClass("UnityEngine", "Font");
    const object_class = try requireClass("UnityEngine", "Object");
    get_font = try requireMethod(text_class, "get_font", 0);
    get_lookup = try requireMethod(asset_class, "get_characterLookupTable", 0);
    get_fallback = try requireMethod(asset_class, "get_fallbackFontAssetTable", 0);
    has_character = try requireMethod(asset_class, "HasCharacter", 3);
    const font_constructor = try requireMethod(font_class, ".ctor", 1);
    const set_hide_flags = try requireMethod(object_class, "set_hideFlags", 1);
    get_name = class_get_method_from_name(object_class, "get_name", 0);
    get_population_mode = class_get_method_from_name(asset_class, "get_atlasPopulationMode", 0);

    if (windows_path_len > 0) {
        const opened = _wfopen(&windows_path, std.unicode.utf8ToUtf16LeStringLiteral("rb"));
        if (opened) |file| _ = fclose(file);
        if (opened != null) {
            if (loadFont(asset_class, font_class, font_constructor, set_hide_flags, windows_path[0..windows_path_len])) |_| {
                return;
            } else |_| {}
        } else log("the Windows font file could not be opened", .{});
        log("the font installed in Windows could not be used; drawing the bundled font instead", .{});
        @import("hook_status.zig").warn("WindowsFontUnavailable");
        windows_path_len = 0;
        windows_name_count = 0;
    }
    writeFontFile();
    try loadFont(asset_class, font_class, font_constructor, set_hide_flags, font_path[0..font_path_len]);
}

/// Makes the English font asset from the font in `file` and keeps its characters. Fails when
/// Unity makes no font of the file, or none of the replaced characters can be drawn from it.
fn loadFont(asset_class: Ptr, font_class: Ptr, font_constructor: Ptr, set_hide_flags: Ptr, file: []const u16) error{ Missing, Failed }!void {
    const path = string_new_utf16(file.ptr, @intCast(file.len)) orelse return error.Failed;
    const font = object_new(font_class) orelse return error.Failed;
    _ = invoke(font_constructor, font, &.{path});
    if (invoke_failed) return error.Failed;
    // One atlas large enough for every replaced character, so no glyph needs a second page.
    const point_size: i32 = 90;
    const padding: i32 = 9;
    const sdf_antialiased: i32 = 4165; // GlyphRenderMode.SDFAA
    const atlas_size: i32 = 2048;
    const dynamic: i32 = 1; // AtlasPopulationMode.Dynamic
    const multi_atlas = false;
    var created: ?Ptr = null;
    if (class_get_method_from_name(asset_class, "CreateFontAsset", 8)) |create| {
        created = invoke(create, null, &.{ font, &point_size, &padding, &sdf_antialiased, &atlas_size, &atlas_size, &dynamic, &multi_atlas });
    }
    if (created == null) {
        log("single-atlas CreateFontAsset unavailable; using the default", .{});
        const create = try requireMethod(asset_class, "CreateFontAsset", 1);
        created = invoke(create, null, &.{font});
    }
    english_asset = created orelse {
        log("TMP_FontAsset.CreateFontAsset returned no asset", .{});
        return error.Failed;
    };
    // HideAndDontSave: keep the runtime-created objects across scene unloads.
    const hide_and_dont_save: i32 = 61;
    _ = invoke(set_hide_flags, english_asset, &.{&hide_and_dont_save});
    _ = invoke(set_hide_flags, font, &.{&hide_and_dont_save});
    _ = gchandle_new(english_asset, false);
    _ = gchandle_new(font, false);

    // Load every replaced character now and keep its TMP_Character object.
    const own_only = false;
    const try_adding = true;
    var index: usize = 0;
    while (replaced(index)) |unicode| : (index += 1) {
        const char: u16 = @intCast(unicode);
        _ = invoke(has_character.?, english_asset, &.{ &char, &own_only, &try_adding });
    }
    const table = invoke(get_lookup, english_asset, null) orelse return error.Failed;
    const table_class = object_get_class(table);
    const contains = try requireMethod(table_class, "ContainsKey", 1);
    const get_item = try requireMethod(table_class, "get_Item", 1);
    var loaded: usize = 0;
    index = 0;
    while (replaced(index)) |unicode| : (index += 1) {
        english_characters[index] = null;
        if (!unboxBool(invoke(contains, table, &.{&unicode}))) continue;
        english_characters[index] = invoke(get_item, table, &.{&unicode});
        if (english_characters[index] != null) loaded += 1;
    }
    // The end of the path, where the file's name is.
    var name_buffer: [120]u8 = undefined;
    log("English font asset created from {s}; {d} of {d} characters loaded", .{ lossy(file[file.len -| name_buffer.len..], &name_buffer), loaded, index });
    if (loaded == 0) return error.Failed;
    setupLegacy(font_class, set_hide_flags);
}

/// Windows fonts for the older text labels, in order: the first one that is installed draws
/// the text, and the later ones draw the characters it lacks. A font chosen from Windows
/// comes first; the next two match the kind of the bundled font; the rest are Japanese.
const legacy_serif_names = [_][]const u16{
    std.unicode.utf8ToUtf16LeStringLiteral("Palatino Linotype"),
    std.unicode.utf8ToUtf16LeStringLiteral("Georgia"),
};
const legacy_sans_names = [_][]const u16{
    std.unicode.utf8ToUtf16LeStringLiteral("Segoe UI"),
    std.unicode.utf8ToUtf16LeStringLiteral("Arial"),
};
const legacy_japanese_names = [_][]const u16{
    std.unicode.utf8ToUtf16LeStringLiteral("Yu Gothic UI"),
    std.unicode.utf8ToUtf16LeStringLiteral("Meiryo UI"),
    std.unicode.utf8ToUtf16LeStringLiteral("MS Gothic"),
};

/// Lossy ASCII copy of UTF-16 text, for the log only.
fn lossy(text: []const u16, buffer: []u8) []const u8 {
    const count = @min(text.len, buffer.len);
    for (text[0..count], 0..) |unit, i| buffer[i] = if (unit >= 0x20 and unit < 0x7f) @intCast(unit) else '?';
    return buffer[0..count];
}

/// The characters of a managed string.
fn managedUnits(string: Ptr) []const u16 {
    const address = @intFromPtr(string);
    const length: usize = @intCast(@max(0, @as(*const i32, @ptrFromInt(address + 16)).*));
    return @as([*]const u16, @ptrFromInt(address + 20))[0..length];
}

/// Whether two font names are the same but for the case of their ASCII letters.
fn sameName(a: []const u16, b: []const u16) bool {
    if (a.len != b.len) return false;
    for (a, b) |x, y| {
        const lower_x = if (x >= 'A' and x <= 'Z') x + 32 else x;
        const lower_y = if (y >= 'A' and y <= 'Z') y + 32 else y;
        if (lower_x != lower_y) return false;
    }
    return true;
}

/// The names Unity lists the installed fonts under, as managed strings.
fn installedFontNames(font_class: Ptr) ?[]const ?Ptr {
    const method = class_get_method_from_name(font_class, "GetOSInstalledFontNames", 0) orelse return null;
    const array = invoke(method, null, null) orelse return null;
    // A managed array: its length is at 0x18 and its elements start at 0x20.
    const length = @as(*const usize, @ptrFromInt(@intFromPtr(array) + 0x18)).*;
    const items: [*]const ?Ptr = @ptrFromInt(@intFromPtr(array) + 0x20);
    return items[0..length];
}

/// Writes to `out` the names under which Unity can open the chosen Windows font, likeliest
/// first, and returns how many. Each name the font may go by is looked up in Unity's list of
/// installed fonts. If none is there, the listed name that begins one of them is taken as
/// the nearest font. Without the list, every name is passed on untested.
fn knownWindowsNames(font_class: Ptr, out: *[windows_names.len][]const u16) usize {
    if (windows_name_count == 0) return 0;
    var count: usize = 0;
    var buffer: [100]u8 = undefined;
    const installed = installedFontNames(font_class) orelse {
        for (windows_names[0..windows_name_count]) |*name| {
            out[count] = name.units[0..name.len];
            count += 1;
        }
        log("older labels: Unity's list of installed fonts is unavailable; the chosen Windows font is tried by each of its names", .{});
        return count;
    };
    for (windows_names[0..windows_name_count]) |*name| {
        const wanted = name.units[0..name.len];
        for (installed) |item| {
            if (!sameName(managedUnits(item orelse continue), wanted)) continue;
            out[count] = wanted;
            count += 1;
            break;
        }
    }
    if (count > 0) {
        log("older labels: Unity lists the chosen Windows font as {s}", .{lossy(out[0], &buffer)});
        return count;
    }
    var best: []const u16 = &.{};
    for (installed) |item| {
        const listed = managedUnits(item orelse continue);
        if (listed.len <= best.len or listed.len > nearest_name.len) continue;
        for (windows_names[0..windows_name_count]) |*name| {
            const wanted = name.units[0..name.len];
            if (wanted.len > listed.len and wanted[listed.len] == ' ' and sameName(wanted[0..listed.len], listed)) best = listed;
        }
    }
    const first = windows_names[0].units[0..windows_names[0].len];
    if (best.len > 0) {
        @memcpy(nearest_name[0..best.len], best);
        out[0] = nearest_name[0..best.len];
        var first_buffer: [100]u8 = undefined;
        log("older labels: Unity does not list {s}; the nearest it lists is {s}", .{ lossy(first, &first_buffer), lossy(out[0], &buffer) });
        return 1;
    }
    log("older labels: none of Unity's {d} installed fonts goes by a name of the chosen Windows font ({s}); they get the usual fonts", .{ installed.len, lossy(first, &buffer) });
    // What it does list that starts with the same word, to see how the names differ.
    const word = first[0 .. std.mem.indexOfScalar(u16, first, ' ') orelse first.len];
    var shown: usize = 0;
    for (installed) |item| {
        const listed = managedUnits(item orelse continue);
        if (listed.len < word.len or !sameName(listed[0..word.len], word)) continue;
        log("  Unity lists: {s}", .{lossy(listed, &buffer)});
        shown += 1;
        if (shown == 12) break;
    }
    return 0;
}

fn setupLegacy(font_class: Ptr, set_hide_flags: Ptr) void {
    const class = findClass("UnityEngine.UI", "Text") orelse {
        log("missing class UnityEngine.UI.Text; older text labels keep the game's font", .{});
        return;
    };
    legacy_get_font = class_get_method_from_name(class, "get_font", 0) orelse return;
    legacy_set_font = class_get_method_from_name(class, "set_font", 1) orelse return;
    const string_class = findClass("System", "String") orelse return;
    // Font.CreateDynamicFontFromOSFont(string[] fontnames, int size): the overload whose
    // first parameter is an array.
    var create: ?Ptr = null;
    var iterator: ?Ptr = null;
    while (class_get_methods(font_class, &iterator)) |method| {
        if (!std.mem.eql(u8, std.mem.span(method_get_name(method)), "CreateDynamicFontFromOSFont")) continue;
        if (method_get_param_count(method) != 2) continue;
        const first = method_get_param(method, 0) orelse continue;
        if (type_get_type(first) == 0x1d) create = method; // IL2CPP_TYPE_SZARRAY
    }
    const method = create orelse {
        log("missing Font.CreateDynamicFontFromOSFont(string[], int); older text labels keep the game's font", .{});
        return;
    };
    const latin_names: []const []const u16 = if (sans) &legacy_sans_names else &legacy_serif_names;
    var chosen: [windows_names.len][]const u16 = undefined;
    const chosen_names: []const []const u16 = chosen[0..knownWindowsNames(font_class, &chosen)];
    const names = array_new(string_class, chosen_names.len + latin_names.len + legacy_japanese_names.len) orelse return;
    // Elements of a reference array start after its 32-byte header; each is stored through
    // the collector's write barrier.
    const slots: [*]?Ptr = @ptrFromInt(@intFromPtr(names) + 0x20);
    var slot: usize = 0;
    for ([_][]const []const u16{ chosen_names, latin_names, &legacy_japanese_names }) |list| for (list) |name| {
        const string = string_new_utf16(name.ptr, @intCast(name.len)) orelse return;
        gc_wbarrier_set_field(names, @ptrCast(&slots[slot]), string);
        slot += 1;
    };
    const size: i32 = 24;
    const font = invoke(method, null, &.{ names, &size }) orelse {
        log("Windows fonts for older text labels could not be loaded; they keep the game's font", .{});
        return;
    };
    const hide_and_dont_save: i32 = 61;
    _ = invoke(set_hide_flags, font, &.{&hide_and_dont_save});
    _ = gchandle_new(font, false);
    legacy_class = class;
    english_font = font;
    describeFont("English Font for older labels", font);
}

/// Logs what a Font can draw for an older text label, once at start.
fn describeFont(label: []const u8, font: Ptr) void {
    const font_class = object_get_class(font);
    var dynamic = false;
    if (class_get_method_from_name(font_class, "get_dynamic", 0)) |method| dynamic = unboxBool(invoke(method, font, null));
    var material: ?Ptr = null;
    if (class_get_method_from_name(font_class, "get_material", 0)) |method| material = invoke(method, font, null);
    var texture: ?Ptr = null;
    var format: i32 = -1;
    var width: i32 = -1;
    if (material) |found| if (class_get_method_from_name(object_get_class(found), "get_mainTexture", 0)) |method| {
        texture = invoke(method, found, null);
    };
    if (texture) |found| {
        const texture_class = object_get_class(found);
        if (class_get_method_from_name(texture_class, "get_format", 0)) |method| if (invoke(method, found, null)) |boxed| {
            format = @as(*const i32, @ptrCast(@alignCast(object_unbox(boxed)))).*;
        };
        if (class_get_method_from_name(texture_class, "get_width", 0)) |method| if (invoke(method, found, null)) |boxed| {
            width = @as(*const i32, @ptrCast(@alignCast(object_unbox(boxed)))).*;
        };
    }
    var drawn = false;
    const size: i32 = 24;
    const style: i32 = 0;
    const letters = std.unicode.utf8ToUtf16LeStringLiteral("Ab");
    if (class_get_method_from_name(font_class, "RequestCharactersInTexture", 3)) |method| {
        if (string_new_utf16(letters, letters.len)) |string| _ = invoke(method, font, &.{ string, &size, &style });
    }
    var info: [256]u8 = std.mem.zeroes([256]u8);
    var uv_width: f32 = 0;
    var advance: f32 = 0;
    var iterator: ?Ptr = null;
    while (class_get_methods(font_class, &iterator)) |method| {
        if (!std.mem.eql(u8, std.mem.span(method_get_name(method)), "GetCharacterInfo") or method_get_param_count(method) != 4) continue;
        const letter: u16 = 'A';
        drawn = unboxBool(invoke(method, font, &.{ &letter, &info, &size, &style }));
        // CharacterInfo: index, uv (4 floats), vert (4 floats), width (the advance), size,
        // style, flipped.
        advance = @as(*align(1) const f32, @ptrCast(&info[0x24])).*;
        uv_width = @as(*align(1) const f32, @ptrCast(&info[0x0c])).*;
        break;
    }
    var name_buffer: [80]u8 = undefined;
    const name = if (get_name) |getter| ascii(invoke(getter, font, null), &name_buffer) else "?";
    log("{s} {s}: dynamic {}, material {}, texture {} (format {d}, width {d}), 'A' at size 24: {} (uv width {d:.4}, advance {d:.1})", .{
        label, name, dynamic, material != null, texture != null, format, width, drawn, uv_width, advance,
    });
}

fn originalSlot(label: Ptr) *Original {
    const key = @intFromPtr(label);
    var index = (key >> 4) % originals.len;
    for (0..16) |_| {
        const slot = &originals[index];
        if (slot.label == key or slot.label == 0) return slot;
        index = (index + 1) % originals.len;
    }
    return &originals[(key >> 4) % originals.len];
}

/// Whether `text` is a number shown on its own ("29", "x1.05", "+3"): it has characters
/// outside rich-text tags, but no two Latin letters in a row and no Japanese.
fn onlyNumber(text: ?Ptr) bool {
    const object = text orelse return false;
    const address = @intFromPtr(object);
    const length: usize = @intCast(@max(0, @as(*const i32, @ptrFromInt(address + 16)).*));
    const chars: [*]const u16 = @ptrFromInt(address + 20);
    var in_tag = false;
    var run: usize = 0;
    var shown: usize = 0;
    for (chars[0..length]) |unit| {
        if (unit == '<') in_tag = true;
        if (in_tag) {
            if (unit == '>') in_tag = false;
            continue;
        }
        if (unit >= 0x2e80) return false;
        if (unit > ' ') shown += 1;
        run = if ((unit >= 'A' and unit <= 'Z') or (unit >= 'a' and unit <= 'z')) run + 1 else 0;
        if (run == 2) return false;
    }
    return shown > 0;
}

/// Whether `font` is a display font, not one of the fonts the game draws ordinary text in
/// (a00 and its variants, Source Han Sans). Fonts are few and live for the whole session, so
/// the answer for each is kept.
fn displayFont(font: Ptr) bool {
    const Seen = struct { font: usize, display: bool };
    const S = struct {
        var seen: [16]Seen = @splat(.{ .font = 0, .display = false });
    };
    const key = @intFromPtr(font);
    for (S.seen) |entry| if (entry.font == key) return entry.display;
    const getter = get_name orelse return false;
    var buffer: [80]u8 = undefined;
    const name = ascii(invoke(getter, font, null), &buffer);
    const display = !(std.mem.startsWith(u8, name, "a00") or std.mem.startsWith(u8, name, "SourceHan"));
    for (&S.seen) |*entry| if (entry.font == 0) {
        entry.* = .{ .font = key, .display = display };
        break;
    };
    return display;
}

/// Called on the main thread with the text an older text label is about to show (or shows,
/// after it is enabled). Gives the label the English font or its own back. A label showing
/// only a number in a display font keeps that font: older labels draw numbers such as the
/// italic OverDrive multiplier and combo count in fonts of their own, which a different font
/// would redraw upright and out of place. Every other label gets the English font, even
/// before its text arrives: some (the message banners, whose placeholder is a number) are
/// filled without their text being set where the patch sees it.
pub fn onLegacyText(component: Ptr, shown: ?Ptr, english: bool) void {
    if (state != .ready or busy) return;
    const font = english_font orelse return;
    const class = legacy_class orelse return;
    if (!class_is_subclass_of(object_get_class(component), class, false)) return;
    busy = true;
    defer busy = false;
    const current = invoke(legacy_get_font, component, null);
    // The label's own font: the one it has, or the one the English font replaced.
    const own = if (current != font) current else blk: {
        const slot = originalSlot(component);
        break :blk if (slot.label == @intFromPtr(component)) slot.font else first_original;
    };
    const keeps_own = onlyNumber(shown) and own != null and displayFont(own.?);
    const wanted = english and current != null and !keeps_own;
    if (wanted) {
        if (current == font) return;
        const slot = originalSlot(component);
        slot.* = .{ .label = @intFromPtr(component), .font = current };
        if (first_original == null) first_original = current;
        _ = invoke(legacy_set_font, component, &.{font});
        if (legacy_logged < 3) {
            legacy_logged += 1;
            var buffer: [80]u8 = undefined;
            const name = if (get_name) |getter| ascii(invoke(getter, current.?, null), &buffer) else "?";
            log("older text label: font {s} replaced by the English font", .{name});
        }
        return;
    }
    if (current != font) return;
    if (own) |restored| _ = invoke(legacy_set_font, component, &.{restored});
}

fn unboxBool(boxed: ?Ptr) bool {
    const object = boxed orelse return false;
    return @as(*const u8, @ptrCast(object_unbox(object))).* != 0;
}

fn patchAsset(asset: Ptr) void {
    var name_buffer: [80]u8 = undefined;
    const name = if (get_name) |getter| ascii(invoke(getter, asset, null), &name_buffer) else "?";
    const table = invoke(get_lookup, asset, null) orelse {
        log("font asset {s}: no character table", .{name});
        return;
    };
    const table_class = object_get_class(table);
    const contains = class_get_method_from_name(table_class, "ContainsKey", 1) orelse return;
    const set_item = class_get_method_from_name(table_class, "set_Item", 2) orelse return;
    // Only fonts that draw Japanese are changed: the asset itself or a fallback on its own
    // list must have kana. The main fonts are static and take Japanese from dynamic fallbacks,
    // which load glyphs on demand. Key-cap, number and symbol fonts have neither and are left
    // alone; the global fallback list is deliberately not consulted, since it makes every
    // font look Japanese.
    const hiragana_a: u32 = 0x3042;
    const latin_a: u32 = 0x41;
    var japanese = unboxBool(invoke(contains, table, &.{&hiragana_a})) or drawsKana(asset);
    if (!japanese) japanese = fallbackDrawsKana(asset);
    var mode: i32 = -1;
    if (get_population_mode) |method| if (invoke(method, asset, null)) |boxed| {
        mode = @as(*const i32, @ptrCast(@alignCast(object_unbox(boxed)))).*;
    };
    const latin = unboxBool(invoke(contains, table, &.{&latin_a}));
    if (!japanese) {
        log("font asset {s}: left alone (no kana; population mode {d}, has A: {})", .{ name, mode, latin });
        return;
    }
    logFallbacks(asset);

    // Point the font's own entries at the English font's characters. TextMeshPro sees that a
    // character belongs to another font asset and draws it with a matching fallback material,
    // while the font still reports having the character to code that asks it directly.
    var swapped: usize = 0;
    var index: usize = 0;
    while (replaced(index)) |unicode| : (index += 1) {
        const character = english_characters[index] orelse continue;
        _ = invoke(set_item, table, &.{ &unicode, character });
        if (!invoke_failed) swapped += 1;
    }
    log("font asset {s}: {d} characters now use the English font (population mode {d}, had A: {})", .{ name, swapped, mode, latin });
}

/// True when the asset can add kana from its own source font.
fn drawsKana(asset: Ptr) bool {
    const method = has_character orelse return false;
    const hiragana_char: u16 = 0x3042;
    const own_only = false;
    const try_adding = true;
    return unboxBool(invoke(method, asset, &.{ &hiragana_char, &own_only, &try_adding }));
}

fn fallbackDrawsKana(asset: Ptr) bool {
    const list = invoke(get_fallback, asset, null) orelse return false;
    const list_class = object_get_class(list);
    const get_count = class_get_method_from_name(list_class, "get_Count", 0) orelse return false;
    const get_item = class_get_method_from_name(list_class, "get_Item", 1) orelse return false;
    const boxed = invoke(get_count, list, null) orelse return false;
    const count = @as(*const i32, @ptrCast(@alignCast(object_unbox(boxed)))).*;
    var index: i32 = 0;
    while (index < count) : (index += 1) {
        const item = invoke(get_item, list, &.{&index}) orelse continue;
        if (item == english_asset) continue;
        const table = invoke(get_lookup, item, null) orelse continue;
        const hiragana_a: u32 = 0x3042;
        if (class_get_method_from_name(object_get_class(table), "ContainsKey", 1)) |contains| {
            if (unboxBool(invoke(contains, table, &.{&hiragana_a}))) return true;
        }
        if (drawsKana(item)) return true;
    }
    return false;
}

fn logFallbacks(asset: Ptr) void {
    const list = invoke(get_fallback, asset, null) orelse return;
    const list_class = object_get_class(list);
    const get_count = class_get_method_from_name(list_class, "get_Count", 0) orelse return;
    const get_item = class_get_method_from_name(list_class, "get_Item", 1) orelse return;
    const boxed = invoke(get_count, list, null) orelse return;
    const count = @as(*const i32, @ptrCast(@alignCast(object_unbox(boxed)))).*;
    var index: i32 = 0;
    while (index < count) : (index += 1) {
        const item = invoke(get_item, list, &.{&index}) orelse continue;
        var buffer: [80]u8 = undefined;
        log("  fallback {d}: {s}", .{ index, if (get_name) |getter| ascii(invoke(getter, item, null), &buffer) else "?" });
    }
}

fn isText(component: Ptr) bool {
    const class = object_get_class(component);
    for (known_classes[0..known_class_count]) |known| if (known.class == class) return known.is_text;
    const is_text = class_is_subclass_of(class, text_class, false);
    var parent_name: [*:0]const u8 = "";
    if (class_get_parent(class)) |parent| parent_name = class_get_name(parent);
    log("text class {s}.{s} (parent {s}): {s}", .{
        std.mem.span(class_get_namespace(class)), std.mem.span(class_get_name(class)),
        std.mem.span(parent_name),                if (is_text) "TextMeshPro" else "not TextMeshPro",
    });
    if (known_class_count < known_classes.len) {
        known_classes[known_class_count] = .{ .class = class, .is_text = is_text };
        known_class_count += 1;
    }
    return is_text;
}

/// Called on the main thread whenever the game assigns or enables a text component.
pub fn onText(component: Ptr) void {
    if (state == .off or state == .failed or busy) return;
    busy = true;
    defer busy = false;
    if (state == .pending) {
        setup() catch {
            state = .failed;
            log("English font disabled; the game's fonts are unchanged", .{});
            @import("hook_status.zig").warn("EnglishFontUnavailable");
            return;
        };
        state = .ready;
    }
    if (!isText(component)) return;
    const asset = invoke(get_font, component, null) orelse return;
    if (asset == english_asset) return;
    for (seen_assets[0..seen_asset_count]) |seen| if (seen == asset) return;
    if (seen_asset_count == seen_assets.len) return;
    seen_assets[seen_asset_count] = asset;
    seen_asset_count += 1;
    patchAsset(asset);
}

fn symbol(comptime T: type, module: *winapi.HMODULE, name: [*:0]const u8) error{Missing}!T {
    return @ptrCast(winapi.GetProcAddress(module, name) orelse return error.Missing);
}

/// Resolves the runtime exports. Managed code is first touched from `onText`.
pub fn init(module: *winapi.HMODULE) void {
    var exe: [512]u16 = undefined;
    const length = GetModuleFileNameW(null, &exe, exe.len);
    if (length == 0 or length >= exe.len) return;
    var directory: usize = length;
    while (directory > 0 and exe[directory - 1] != '\\') directory -= 1;
    @memcpy(font_path[0..directory], exe[0..directory]);
    @memcpy(font_path[directory..][0..font_file_name.len], font_file_name);
    font_path_len = directory + font_file_name.len;
    @memcpy(log_path[0..directory], exe[0..directory]);
    @memcpy(log_path[directory..][0..log_file_name.len], log_file_name);
    log_path[directory + log_file_name.len] = 0;
    if (_wfopen(&log_path, std.unicode.utf8ToUtf16LeStringLiteral("wb"))) |file| _ = fclose(file);

    resolve(module) catch {
        log("IL2CPP runtime exports are missing; English font disabled", .{});
        @import("hook_status.zig").warn("EnglishFontUnavailable");
        return;
    };
    state = .pending;
}

fn resolve(module: *winapi.HMODULE) error{Missing}!void {
    domain_get = try symbol(@TypeOf(domain_get), module, "il2cpp_domain_get");
    domain_get_assemblies = try symbol(@TypeOf(domain_get_assemblies), module, "il2cpp_domain_get_assemblies");
    assembly_get_image = try symbol(@TypeOf(assembly_get_image), module, "il2cpp_assembly_get_image");
    class_from_name = try symbol(@TypeOf(class_from_name), module, "il2cpp_class_from_name");
    class_get_method_from_name = try symbol(@TypeOf(class_get_method_from_name), module, "il2cpp_class_get_method_from_name");
    class_get_methods = try symbol(@TypeOf(class_get_methods), module, "il2cpp_class_get_methods");
    class_get_name = try symbol(@TypeOf(class_get_name), module, "il2cpp_class_get_name");
    class_get_namespace = try symbol(@TypeOf(class_get_namespace), module, "il2cpp_class_get_namespace");
    class_get_parent = try symbol(@TypeOf(class_get_parent), module, "il2cpp_class_get_parent");
    class_is_subclass_of = try symbol(@TypeOf(class_is_subclass_of), module, "il2cpp_class_is_subclass_of");
    method_get_name = try symbol(@TypeOf(method_get_name), module, "il2cpp_method_get_name");
    method_get_param_count = try symbol(@TypeOf(method_get_param_count), module, "il2cpp_method_get_param_count");
    runtime_invoke = try symbol(@TypeOf(runtime_invoke), module, "il2cpp_runtime_invoke");
    object_new = try symbol(@TypeOf(object_new), module, "il2cpp_object_new");
    object_get_class = try symbol(@TypeOf(object_get_class), module, "il2cpp_object_get_class");
    object_unbox = try symbol(@TypeOf(object_unbox), module, "il2cpp_object_unbox");
    string_new_utf16 = try symbol(@TypeOf(string_new_utf16), module, "il2cpp_string_new_utf16");
    gchandle_new = try symbol(@TypeOf(gchandle_new), module, "il2cpp_gchandle_new");
    method_get_param = try symbol(@TypeOf(method_get_param), module, "il2cpp_method_get_param");
    type_get_type = try symbol(@TypeOf(type_get_type), module, "il2cpp_type_get_type");
    array_new = try symbol(@TypeOf(array_new), module, "il2cpp_array_new");
    gc_wbarrier_set_field = try symbol(@TypeOf(gc_wbarrier_set_field), module, "il2cpp_gc_wbarrier_set_field");
}
