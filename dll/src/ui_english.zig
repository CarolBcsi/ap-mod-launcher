//! Translate both assigned and prefab-serialized native UI labels.
//! MinHook supplies relocated original trampolines; game methods keep their ABI.
const std = @import("std");
const winapi = @import("winapi.zig");
const SetterFn = *const fn (*anyopaque, ?*anyopaque, ?*anyopaque) callconv(.c) void;
const EnableFn = *const fn (*anyopaque, ?*anyopaque) callconv(.c) void;
const GetterFn = *const fn (*anyopaque, ?*anyopaque) callconv(.c) ?*anyopaque;

extern fn MH_Initialize() callconv(.winapi) i32;
extern fn MH_CreateHook(*anyopaque, *const anyopaque, *?*anyopaque) callconv(.winapi) i32;
extern fn MH_EnableHook(?*anyopaque) callconv(.winapi) i32;
extern "c" fn _wfopen([*:0]const u16, [*:0]const u16) ?*anyopaque;
extern "c" fn fwrite([*]const u8, usize, usize, *anyopaque) usize;
extern "c" fn fclose(*anyopaque) i32;
extern "kernel32" fn AcquireSRWLockExclusive(*usize) callconv(.winapi) void;
extern "kernel32" fn ReleaseSRWLockExclusive(*usize) callconv(.winapi) void;

/// Called on the game's main thread each time the game sets a text; see `Options.on_text`
/// in root.zig.
pub var on_text: ?*const fn () void = null;
/// Finds the Japanese of an English table text still shown after a switch to Japanese; set
/// by root.zig. See jp_table_memory.zig.
pub var table_japanese: ?*const fn ([]const u16, []u16) ?[]const u16 = null;

/// A mark a launcher shows in place of the client's test-build notice; see
/// `Options.notice_mark` in root.zig.
pub const NoticeMark = struct {
    /// What the mark says: ASCII, at most 64 characters.
    text: []const u8,
    font_size: f32 = 22,
    /// Space added between letters, in hundredths of the font size.
    letter_spacing: f32 = 8,
    /// Distance of the mark from the right and the bottom edge of the screen.
    from_right: f32 = 28,
    from_bottom: f32 = 6,
};
var notice_mark: ?NoticeMark = null;
var notice_mark_buffer: [64]u16 = undefined;
var notice_mark_text: []const u16 = &.{};

/// Sets or clears the mark. Call it before the hooks are installed.
pub fn setNoticeMark(mark: ?NoticeMark) void {
    notice_mark = null;
    const wanted = mark orelse return;
    if (wanted.text.len == 0 or wanted.text.len > notice_mark_buffer.len) return;
    for (wanted.text, 0..) |byte, i| notice_mark_buffer[i] = byte;
    notice_mark_text = notice_mark_buffer[0..wanted.text.len];
    notice_mark = wanted;
}

/// Where text without English is written for the launcher to translate (catalog_files.zig);
/// null: not written.
pub var missing_file: ?[*:0]const u16 = null;
/// Where `LateText` lists the text it catches (a diagnostic beside the DLL); null: not written.
pub var late_text_file: ?[*:0]const u16 = null;
var missing_mutex: usize = 0;
var missing_hashes: [4096]u64 = @splat(0);
var missing_count: usize = 0;

/// Writes a text that has no English to `missing_file`, once per session and for at most
/// `missing_hashes.len` texts: UTF-16LE, ended by a 0 unit (texts have line breaks).
/// Developer placeholders would fill that budget before real labels, so text starting with
/// "MI_", "jp" or "TODO" (how the layouts mark Chinese and unfinished placeholder text) is
/// skipped, and so is text with no Japanese characters at all. Text of kanji alone is kept:
/// many real labels are written that way.
fn recordMissing(source: []const u16) void {
    const target = missing_file orelse return;
    if (source.len > 2048) return;
    const placeholders = [_][]const u16{
        std.unicode.utf8ToUtf16LeStringLiteral("MI_"),
        std.unicode.utf8ToUtf16LeStringLiteral("jp"),
        std.unicode.utf8ToUtf16LeStringLiteral("TODO"),
    };
    for (placeholders) |prefix| if (std.mem.startsWith(u16, source, prefix)) return;
    var has_cjk = false;
    for (source) |unit| if ((unit >= 0x3040 and unit <= 0x30ff) or (unit >= 0x3400 and unit <= 0x9fff)) {
        has_cjk = true;
        break;
    };
    if (!has_cjk) return;
    const bytes = std.mem.sliceAsBytes(source);
    const hash = std.hash.Fnv1a_64.hash(bytes);
    AcquireSRWLockExclusive(&missing_mutex);
    defer ReleaseSRWLockExclusive(&missing_mutex);
    for (missing_hashes[0..missing_count]) |seen| if (seen == hash) return;
    if (missing_count == missing_hashes.len) return;
    missing_hashes[missing_count] = hash;
    missing_count += 1;
    const file = _wfopen(target, std.unicode.utf8ToUtf16LeStringLiteral("ab")) orelse return;
    defer _ = fclose(file);
    _ = fwrite(bytes.ptr, 1, bytes.len, file);
    _ = fwrite(&.{ 0, 0 }, 1, 2, file);
}

pub fn HooksJP(comptime String: type) type {
    return HooksForClient(String, true);
}

fn HooksForClient(comptime String: type, comptime jp: bool) type {
    return struct {
        const Self = @This();
        const english = @import("english-jp.zig"); // the old CB2 client's catalog is gone
        const setter_rvas = if (jp) [_]usize{ 0xd4138d0, 0xcfe6d30, 0x533edc0, 0x532f9d0 } else [_]usize{ 0x9778c10, 0x93556f0, 0x1e635e0, 0x1e567a0 };
        const EnableEntry = struct { rva: usize, getter: usize, setter_index: usize };
        const enables = if (jp) [_]EnableEntry{
            .{ .rva = 0xd412260, .getter = 0x66134d0, .setter_index = 0 },
            .{ .rva = 0x532d2e0, .getter = 0x532f5b0, .setter_index = 3 },
            .{ .rva = 0x5338050, .getter = 0x533e500, .setter_index = 2 },
            .{ .rva = 0xcf95f70, .getter = 0xcfe5580, .setter_index = 1 },
        } else [_]EnableEntry{
            .{ .rva = 0x97775a0, .getter = 0x3ff8040, .setter_index = 0 },
            .{ .rva = 0x1e54180, .getter = 0x1e563d0, .setter_index = 3 },
            .{ .rva = 0x1e5c550, .getter = 0x1e62d20, .setter_index = 2 },
            .{ .rva = 0x9304990, .getter = 0x9353f40, .setter_index = 1 },
        };
        var base: usize = 0;

        /// TMP_Text.get_preferredWidth, while English is shown, on a label that is not yet
        /// switched on. The game fills some labels before showing them, such as the tags on a
        /// Kibo card in Kibo Fight, and measures the text as it sets it. English letters come
        /// from the English font, a second font beside the label's own, and measuring them
        /// builds a second mesh, which on a label never switched on fails with a null
        /// reference. The game then abandoned the whole card: every Kibo lineup in English
        /// showed only blank cards. Japanese needs no second mesh and was always measured.
        ///
        /// Such a label is given a width from its font size and length instead, without
        /// measuring. It is measured for real once shown.
        const PreferredWidth = struct {
            const rva = 0xcfe52b0; // TMP_Text.get_preferredWidth
            const active_in_hierarchy_rva = 0xd0e06b0; // GameObject.get_activeInHierarchy
            const game_object_rva = 0xd0dcab0; // Component.get_gameObject
            const text_getter_rva = 0xcfe5580; // TMP_Text.get_text
            const font_size_offset = 0x20c; // TMP_Text.m_fontSize
            var original: ?*anyopaque = null;
            var estimated: u32 = 0;

            fn detour(label: *anyopaque, method: ?*anyopaque) callconv(.c) f32 {
                const measure: *const fn (*anyopaque, ?*anyopaque) callconv(.c) f32 = @ptrCast(original.?);
                if (!@import("jp_language.zig").isEnglish()) return measure(label, method);
                const game_object: GetterFn = @ptrFromInt(base + game_object_rva);
                const active: *const fn (*anyopaque, ?*anyopaque) callconv(.c) bool = @ptrFromInt(base + active_in_hierarchy_rva);
                const object = game_object(label, null) orelse return measure(label, method);
                if (active(object, null)) return measure(label, method);
                const text_getter: GetterFn = @ptrFromInt(base + text_getter_rva);
                const text: *String = @ptrCast(@alignCast(text_getter(label, null) orelse return 0));
                const size = @as(*align(1) const f32, @ptrFromInt(@intFromPtr(label) + font_size_offset)).*;
                estimated += 1;
                if (estimated <= 3 or estimated % 1000 == 0)
                    @import("jp_font.zig").log("width of a label not yet shown estimated instead of measured ({d} so far)", .{estimated});
                return @as(f32, @floatFromInt(text.slice().len)) * size * 0.55;
            }

            fn init() void {
                if (MH_CreateHook(@ptrFromInt(base + rva), &detour, &original) != 0)
                    @import("hook_status.zig").warn("PreferredWidthHookFailed");
            }
        };

        fn objectName(object: *anyopaque) []const u16 {
            const get_name: GetterFn = @ptrFromInt(base + 0xd0e6ae0);
            const name: *String = @ptrCast(@alignCast(get_name(object, null) orelse return &.{}));
            return name.slice();
        }

        /// Many labels are set to drop whatever does not fit their box, which suits short
        /// Japanese names: an English name loses its last letters. Such a label is switched
        /// to the text engine's own auto-sizing instead, between its normal size and 60% of
        /// it, so the text shrinks until it fits. Text that still does not fit at the smallest
        /// size is cut as before. Labels that already auto-size are left alone.
        ///
        /// Labels that let text run past their box are also left alone: most of them overflow
        /// harmlessly, and shrinking them all would make English text smaller across the game
        /// for no gain. The exceptions are the ones in `clipped`, where the overflow runs into
        /// the edge of a list and is cut there.
        const Fit = struct {
            // TMP_Text fields, fixed by the accessors jp_compatibility.zig checks.
            const overflow_mode_offset = 0x308;
            const auto_size_offset = 0x260;
            const font_size_offset = 0x20c;
            const ellipsis = 1;
            const truncate = 3;
            const smallest = 0.6;

            /// Overflowing labels that a list edge clips, as object name and parent name.
            const clipped = [_][2][]const u16{
                // The banner name in the selected row of the gacha page's banner list.
                .{ std.unicode.utf8ToUtf16LeStringLiteral("txt_name"), std.unicode.utf8ToUtf16LeStringLiteral("FX_text") },
                // An outfit's name and its wearer on a shop card, right-aligned in a box 302
                // wide; a longer name runs left into the card's edge.
                .{ std.unicode.utf8ToUtf16LeStringLiteral("txt_name"), std.unicode.utf8ToUtf16LeStringLiteral("info_name") },
                .{ std.unicode.utf8ToUtf16LeStringLiteral("txt_nameHero"), std.unicode.utf8ToUtf16LeStringLiteral("info_name") },
            };
            /// Text this short fits every label in `clipped` at full size, so it is not
            /// worth asking the engine for the label's name.
            const short_text = 14;

            /// Descriptions that the game shows on one line, in a box several lines high.
            /// Shrunk to fit the width they became tiny; they are wrapped instead, and shrink
            /// only as far as their box's height needs.
            const wrapped = [_][2][]const u16{
                // A Kibo skill's tooltip in Kibo Fight.
                .{ std.unicode.utf8ToUtf16LeStringLiteral("txtSkillDesc"), std.unicode.utf8ToUtf16LeStringLiteral("img_bg") },
            };
            /// Text this short fits a description box on one line.
            const short_description = 40;

            fn isWrapped(label: *anyopaque) bool {
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const name = objectName(label);
                for (wrapped) |entry| {
                    if (!std.mem.eql(u16, name, entry[0])) continue;
                    const parent = get_parent(get_transform(label, null) orelse return false, null) orelse return false;
                    if (std.mem.eql(u16, objectName(parent), entry[1])) return true;
                }
                return false;
            }

            fn isClipped(label: *anyopaque) bool {
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const name = objectName(label);
                for (clipped) |entry| {
                    if (!std.mem.eql(u16, name, entry[0])) continue;
                    const parent = get_parent(get_transform(label, null) orelse return false, null) orelse return false;
                    if (std.mem.eql(u16, objectName(parent), entry[1])) return true;
                }
                return false;
            }

            /// `length` is the length of the text being set, or 0 when it is not known.
            fn apply(label: *anyopaque, length: usize) void {
                const address = @intFromPtr(label);
                if (@as(*const u8, @ptrFromInt(address + auto_size_offset)).* != 0) return;
                const mode = @as(*align(1) const i32, @ptrFromInt(address + overflow_mode_offset)).*;
                if (mode != ellipsis and mode != truncate) {
                    if (length <= short_text or !isClipped(label)) return;
                }
                const size = @as(*align(1) const f32, @ptrFromInt(address + font_size_offset)).*;
                if (!(size > 1)) return;
                const set_size: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe6110);
                const set_smallest: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe6160);
                const set_auto: *const fn (*anyopaque, bool, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe5c90);
                set_size(label, size, null); // TMP_Text.set_fontSizeMax
                set_smallest(label, size * smallest, null); // TMP_Text.set_fontSizeMin
                set_auto(label, true, null); // TMP_Text.set_enableAutoSizing
                if (length > short_description and isWrapped(label)) {
                    const set_wrapping: *const fn (*anyopaque, bool, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe5da0);
                    set_wrapping(label, true, null); // TMP_Text.set_enableWordWrapping
                }
            }

            /// Whether the setter at `index` of `setter_rvas` belongs to a TMP_Text class.
            fn applies(comptime index: usize) bool {
                return jp and (index == 1 or index == 3);
            }
        };

        /// Labels in a narrow box that wraps. That suits Japanese, and English of two words
        /// ("Quest Items"), but a long single word is broken in the middle ("Equipmen" / "t").
        /// Such a word is put on one line instead.
        ///
        /// Where neighbours leave no room (`shrink`), the word is also shrunk to the box, as
        /// `Fit` does, and any other text gets the label's own settings back, because lists
        /// reuse their cells. Where the box sits in a wider button, the word simply runs past
        /// the box at full size.
        const TabName = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            // TMP_Text fields: m_enableWordWrapping, and m_fontSizeBase, which keeps the
            // size the label was given while auto-sizing changes m_fontSize.
            const wrapping_offset = 0x300;
            const base_size_offset = 0x214;
            const Label = struct { name: []const u16, parent: []const u16, shrink: bool };
            const labels = blk: {
                @setEvalBranchQuota(4_000); // the names are converted at compile time
                break :blk [_]Label{
                    // Tab names under an icon, as in the bag's sidebar: the common vertical tab
                    // cell, 76 wide between its neighbours.
                    .{ .name = utf16("txt_offName"), .parent = utf16("FitRoot_Off"), .shrink = true },
                    .{ .name = utf16("txt_onName"), .parent = utf16("FitRoot_On"), .shrink = true },
                    // "Recommended" on the Kibo selection bar: a box two Japanese characters
                    // wide (44) in the middle of a button 299 wide.
                    .{ .name = utf16("text"), .parent = utf16("btn_recommend"), .shrink = false },
                    .{ .name = utf16("text"), .parent = utf16("btn_Unrecommend"), .shrink = false },
                    // A Kibo farm station: "Requirements" over the requirement tags (a box 88
                    // wide), and "Dispatch" in the "+" bubble over a station (67 wide, in a
                    // bubble 172 wide).
                    .{ .name = utf16("text"), .parent = utf16("conditionContent"), .shrink = false },
                    .{ .name = utf16("text"), .parent = utf16("pivot"), .shrink = false },
                };
            };
            /// Shorter words fit the box at full size.
            const shortest = 8;
            const longest = 24;

            fn singleWord(text: []const u16) bool {
                if (text.len < shortest or text.len > longest) return false;
                for (text) |unit| switch (unit) {
                    'A'...'Z', 'a'...'z', '-', '\'' => {},
                    else => return false,
                };
                return true;
            }

            fn find(label: *anyopaque) ?Label {
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const name = objectName(label);
                for (labels) |entry| {
                    if (!std.mem.eql(u16, name, entry.name)) continue;
                    const parent = get_parent(get_transform(label, null) orelse return null, null) orelse return null;
                    if (std.mem.eql(u16, objectName(parent), entry.parent)) return entry;
                }
                return null;
            }

            /// `text` is what the label is about to show.
            fn apply(label: *anyopaque, text: []const u16) void {
                const address = @intFromPtr(label);
                const auto = @as(*const u8, @ptrFromInt(address + Fit.auto_size_offset)).* != 0;
                const wraps = @as(*const u8, @ptrFromInt(address + wrapping_offset)).* != 0;
                const fitted = auto and !wraps; // the state `shrink` leaves a label in
                const word = singleWord(text);
                if (word == fitted) return;
                if (word and (auto or !wraps)) return; // not a label of this kind, or done
                const entry = find(label) orelse return;
                const size = @as(*align(1) const f32, @ptrFromInt(address + base_size_offset)).*;
                if (!(size > 1)) return;
                const set_wrapping: *const fn (*anyopaque, bool, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe5da0);
                const set_auto: *const fn (*anyopaque, bool, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe5c90);
                if (!entry.shrink) {
                    if (word) set_wrapping(label, false, null); // TMP_Text.set_enableWordWrapping
                } else if (word) {
                    const set_size: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe6110);
                    const set_smallest: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe6160);
                    set_wrapping(label, false, null); // TMP_Text.set_enableWordWrapping
                    set_size(label, size, null); // TMP_Text.set_fontSizeMax
                    set_smallest(label, size * Fit.smallest, null); // TMP_Text.set_fontSizeMin
                    set_auto(label, true, null); // TMP_Text.set_enableAutoSizing
                } else {
                    const set_font_size: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe61b0);
                    set_auto(label, false, null);
                    set_wrapping(label, true, null);
                    set_font_size(label, size, null); // TMP_Text.set_fontSize
                }
            }

            fn applyTo(label: *anyopaque, text: ?*anyopaque) void {
                const string: *String = @ptrCast(@alignCast(text orelse return));
                apply(label, string.slice());
            }
        };

        /// Story text that is read at length. At the size chosen for Japanese, whose characters
        /// fill their square, the English font's lower-case letters come out small, so these
        /// labels get a larger size while English is shown and their own size back otherwise.
        ///
        /// The game does not keep the size its layout files give these labels (the dialogue
        /// line is 36 there and 25 on screen), so a label is recognised by its class, name and
        /// parent, and the size it had is remembered for the way back. They are LHyperText
        /// labels, a class little else uses, so other labels are ruled out by their class
        /// alone, without asking the engine for names.
        ///
        /// A label of another class (`story = false`) is looked at only when its size is
        /// near `from`, the size its layout file gives it, or up to its English size.
        /// `one_line` turns off its wrapping and lets the text run past its box, for a box
        /// sized to Japanese; such a box cuts off text, so `Fit` will have switched the label
        /// to auto-sizing, which is turned off again.
        const Larger = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            const Label = struct {
                name: []const u16,
                parent: []const u16,
                english: f32,
                story: bool = true,
                from: f32 = 0,
                one_line: bool = false,
                /// Turns wrapping on while English is shown, for a label that relies on the
                /// text's own line breaks: at the larger size a long line would run off screen.
                wrap: bool = false,
                /// Opacity of the label's shadow (its style's underlay) while English is
                /// shown; 0 leaves it alone.
                shadow: f32 = 0,
            };
            const labels = blk: {
                @setEvalBranchQuota(4_000); // the names are converted at compile time
                break :blk [_]Label{
                    // The line being spoken: in the dialogue box, and with no box while the
                    // player keeps control. The speaker's name above it is 44.
                    // Its shadow is black at half opacity, which reads grey and lets thin English
                    // letters blend into bright scenery, so it is darker in English.
                    .{ .name = utf16("txt_content"), .parent = utf16("TipBg"), .english = 34, .shadow = 0.85 },
                    // A line in the Story Replay list, under a name of 36.
                    .{ .name = utf16("txt_Content"), .parent = utf16("go_content"), .english = 34 },
                    // The name of a region, shown over a streak of light as you enter it: 22 in a
                    // box 337 wide and one line high, which cuts off a second line.
                    .{ .name = utf16("txtMsg"), .parent = utf16("pre_areaMsg"), .english = 40, .story = false, .from = 22, .one_line = true },
                    // "Achievement Unlocked" in the popup: a box 160 wide that wraps, just above a
                    // rule, where a second line falls on the rule. On one line it fits above it.
                    .{ .name = utf16("text_ach"), .parent = utf16("texroot_top"), .english = 22, .story = false, .from = 21.46, .one_line = true },
                    // The quest's name in the banner shown as a quest starts or is completed, over
                    // "- Quest Start -": 28 in a box 495 wide and one line high. Made the size of a
                    // region's name.
                    .{ .name = utf16("taskName"), .parent = utf16("board"), .english = 40, .story = false, .from = 28, .one_line = true },
                    // Narration read on a black screen, in a story scene and in the dialogue
                    // window: 28, centred in the middle of the screen, a few words at a time. It
                    // does not wrap, and breaks lines only where the text does.
                    .{ .name = utf16("BlackText"), .parent = utf16("BlackNode"), .english = 42, .story = false, .from = 28, .wrap = true },
                };
            };
            const story_class_name = "LHyperText";

            var class_get_name: ?*const fn (*anyopaque) callconv(.c) [*:0]const u8 = null;
            var looked_up = false;
            var story_class: usize = 0;
            var other_classes: [16]usize = @splat(0);
            var other_count: usize = 0;
            /// The size each enlarged label had, to give back when Japanese is shown.
            const Kept = struct { label: usize = 0, size: f32 = 0 };
            var kept: [8]Kept = @splat(.{});
            var next_kept: usize = 0;

            fn isStoryClass(label: *anyopaque) bool {
                const class = @as(*const usize, @ptrCast(@alignCast(label))).*;
                if (class == 0) return false;
                if (class == story_class) return true;
                for (other_classes[0..other_count]) |other| if (other == class) return false;
                if (!looked_up) {
                    looked_up = true;
                    const module: *winapi.HMODULE = @ptrFromInt(base);
                    class_get_name = @ptrCast(winapi.GetProcAddress(module, "il2cpp_class_get_name"));
                }
                const get = class_get_name orelse return false;
                if (std.mem.eql(u8, std.mem.span(get(@ptrFromInt(class))), story_class_name)) {
                    story_class = class;
                    return true;
                }
                if (other_count < other_classes.len) {
                    other_classes[other_count] = class;
                    other_count += 1;
                }
                return false;
            }

            fn find(label: *anyopaque, story: bool, size: f32) ?Label {
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                // Names are asked for only once some entry could match.
                for (labels) |entry| {
                    if (entry.story != story) continue;
                    if (!story and (size < entry.from - 4 or size > entry.english)) continue;
                    break;
                } else return null;
                const name = objectName(label);
                for (labels) |entry| {
                    if (entry.story != story) continue;
                    if (!story and (size < entry.from - 4 or size > entry.english)) continue;
                    if (!std.mem.eql(u16, name, entry.name)) continue;
                    const parent = get_parent(get_transform(label, null) orelse return null, null) orelse return null;
                    if (Placed.named(objectName(parent), entry.parent)) return entry;
                }
                return null;
            }

            fn apply(label: *anyopaque) void {
                const story = isStoryClass(label);
                const address = @intFromPtr(label);
                const auto_sized = @as(*const u8, @ptrFromInt(address + Fit.auto_size_offset)).* != 0;
                if (story and auto_sized) return;
                const size = @as(*align(1) const f32, @ptrFromInt(address + TabName.base_size_offset)).*;
                if (!(size > 1)) return;
                const entry = find(label, story, size) orelse return;
                if (entry.shadow > 0) Shadow.apply(label, entry.shadow);
                if (auto_sized and !entry.one_line) return;
                const set_font_size: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe61b0);
                const set_wrapping: *const fn (*anyopaque, bool, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe5da0); // TMP_Text.set_enableWordWrapping
                if (@import("jp_language.zig").isEnglish()) {
                    if (auto_sized) {
                        const set_auto: *const fn (*anyopaque, bool, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe5c90);
                        set_auto(label, false, null); // TMP_Text.set_enableAutoSizing
                    }
                    if (size >= entry.english) return; // done, or the game's own size is larger
                    if (entry.one_line) {
                        const set_overflow: *const fn (*anyopaque, i32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe6a50);
                        set_wrapping(label, false, null);
                        set_overflow(label, 0, null); // TMP_Text.set_overflowMode: Overflow
                    }
                    if (entry.wrap) set_wrapping(label, true, null);
                    for (&kept) |*slot| if (slot.label == address) {
                        slot.label = 0;
                    };
                    kept[next_kept] = .{ .label = address, .size = size };
                    next_kept = (next_kept + 1) % kept.len;
                    set_font_size(label, entry.english, null); // TMP_Text.set_fontSize
                } else if (size == entry.english) {
                    for (&kept) |*slot| if (slot.label == address) {
                        slot.label = 0;
                        set_font_size(label, slot.size, null);
                        if (entry.wrap) set_wrapping(label, false, null);
                        return;
                    };
                }
            }
        };

        /// The shadow of a label's style (LTextMeshProUGUI.m_Style, an LTMPStyle): made `alpha`
        /// opaque while English is shown, given back its own opacity in Japanese.
        const Shadow = struct {
            const style_offset = 0x800; // LTextMeshProUGUI.m_Style
            const use_underlay_offset = 0x28; // LTMPStyle.useUnderlay
            const underlay_alpha_offset = 0x2c + 12; // LTMPStyle.underlayColor.a
            const refresh_rva = 0x532d870; // LTextMeshProUGUI.RefreshStyle
            const Kept = struct { style: usize = 0, alpha: f32 = 0 };
            var kept: [8]Kept = @splat(.{});
            var next_kept: usize = 0;

            fn apply(label: *anyopaque, alpha: f32) void {
                const style = @as(*align(1) const usize, @ptrFromInt(@intFromPtr(label) + style_offset)).*;
                if (style == 0) return;
                if (@as(*const u8, @ptrFromInt(style + use_underlay_offset)).* == 0) return;
                const current: *align(1) f32 = @ptrFromInt(style + underlay_alpha_offset);
                var wanted = alpha;
                if (@import("jp_language.zig").isEnglish()) {
                    if (current.* == alpha) return;
                    for (&kept) |*slot| if (slot.style == style) {
                        slot.style = 0;
                    };
                    kept[next_kept] = .{ .style = style, .alpha = current.* };
                    next_kept = (next_kept + 1) % kept.len;
                } else {
                    if (current.* != alpha) return;
                    wanted = for (&kept) |*slot| {
                        if (slot.style == style) {
                            slot.style = 0;
                            break slot.alpha;
                        }
                    } else return;
                }
                current.* = wanted;
                const refresh: *const fn (*anyopaque, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + refresh_rva);
                refresh(label, null);
            }
        };

        /// A Kibo's name in its catalogue profile (`modulePetCatalogName/txt_name`), set at 36
        /// with letter spacing 20 right after its number ("NO.7"), with no gap between them.
        /// The spacing spreads a few kana nicely but pulls an English name apart letter by
        /// letter, and the name runs into the number ("NO.7Biribar"). While English is shown
        /// the name gets `tight` spacing and a space before it.
        const CatalogName = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            const spacing_offset = 0x2d0; // TMP_Text.m_characterSpacing
            const from: f32 = 20;
            const tight: f32 = 2;

            /// The text to show in place of `shown`, or null to leave it.
            fn apply(label: *anyopaque, shown: ?*anyopaque) ?*anyopaque {
                const address = @intFromPtr(label);
                const spacing = @as(*align(1) const f32, @ptrFromInt(address + spacing_offset)).*;
                if (spacing != from and spacing != tight) return null;
                const size = @as(*align(1) const f32, @ptrFromInt(address + TabName.base_size_offset)).*;
                if (size != 36) return null;
                if (!std.mem.eql(u16, objectName(label), utf16("txt_name"))) return null;
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const parent = get_parent(get_transform(label, null) orelse return null, null) orelse return null;
                if (!std.mem.eql(u16, objectName(parent), utf16("modulePetCatalogName"))) return null;
                const string: ?*String = @ptrCast(@alignCast(shown));
                const text = if (string) |s| s.slice() else &[_]u16{};
                const japanese = for (text) |unit| {
                    if (unit >= 0x2e80) break true;
                } else false;
                const in_english = @import("jp_language.zig").isEnglish() and !japanese;
                const wanted = if (in_english) tight else from;
                if (spacing != wanted) {
                    const set_spacing: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe5ab0);
                    set_spacing(label, wanted, null); // TMP_Text.set_characterSpacing
                }
                if (!in_english or text.len == 0 or text.len > 120 or text[0] == ' ') return null;
                var buffer: [128]u16 = undefined;
                buffer[0] = ' ';
                @memcpy(buffer[1..][0..text.len], text);
                return @ptrCast(String.fromUtf16(buffer[0 .. text.len + 1]));
            }
        };

        /// Text printed over ruled lines, such as the descriptions on event pages, task
        /// details, map info panels and the tutorial's tip bubbles. The rules are an image
        /// that is a child of the label, stretched over it and tiled, spaced for the
        /// Japanese font's line height. The text engine takes each line's height from the
        /// characters on it, so English lines come out closer together (and a line holding
        /// a Japanese symbol such as a star comes out taller than its neighbours), and the
        /// text drifts off the rules. A line-height tag of 100% makes every line the height
        /// of the label's own font, as in Japanese; the label's line spacing still applies.
        ///
        /// The labels are recognised by that child: one of the names below, stretched over
        /// the label's height. The same names are used for single underlines, which sit at
        /// a fixed height and are left out. The one exception is a description that has a
        /// rule at a fixed height for each line ("dot (1)" and so on), which the tag also
        /// lines up. A label of one line is not changed by the tag.
        const Ruled = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            const tag = utf16("<line-height=100%>");
            const rule_names = [_][]const u16{
                utf16("dot"),     utf16("dotLine"), utf16("imgDot"), utf16("img_line"),
                utf16("imgLine"), utf16("line"),    utf16("linebg"),
            };
            const fixed_rule = utf16("dot (1)");
            const rich_text_offset = 0x32a; // TMP_Text.m_isRichText, as set_richText reads it
            const most_children = 8;

            /// The text to show in place of `shown`, or null to leave it.
            fn wrap(label: *anyopaque, shown: ?*anyopaque) ?*anyopaque {
                const string: *String = @ptrCast(@alignCast(shown orelse return null));
                const text = string.slice();
                if (text.len < 24 or text.len > 900) return null;
                if (std.mem.startsWith(u16, text, tag)) return null;
                if (!@import("jp_language.zig").isEnglish()) return null;
                // With rich text off the tag would be printed.
                if (@as(*const u8, @ptrFromInt(@intFromPtr(label) + rich_text_offset)).* == 0) return null;
                if (!hasRules(label)) return null;
                var buffer: [1024]u16 = undefined;
                @memcpy(buffer[0..tag.len], tag);
                @memcpy(buffer[tag.len..][0..text.len], text);
                return @ptrCast(String.fromUtf16(buffer[0 .. tag.len + text.len]));
            }

            fn hasRules(label: *anyopaque) bool {
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const child_count: *const fn (*anyopaque, ?*anyopaque) callconv(.c) i32 = @ptrFromInt(base + 0xd10de10); // Transform.get_childCount
                const get_child: *const fn (*anyopaque, i32, ?*anyopaque) callconv(.c) ?*anyopaque = @ptrFromInt(base + 0xd10a3d0); // Transform.GetChild
                const Anchor = *const fn (*anyopaque, *[2]f32, ?*anyopaque) callconv(.c) void;
                const anchor_min: Anchor = @ptrFromInt(base + 0xd0fdcf0); // RectTransform.get_anchorMin_Injected
                const anchor_max: Anchor = @ptrFromInt(base + 0xd0fdc50); // RectTransform.get_anchorMax_Injected
                const transform = get_transform(label, null) orelse return false;
                const count = child_count(transform, null);
                if (count <= 0 or count > most_children) return false;
                var index: i32 = 0;
                while (index < count) : (index += 1) {
                    const child = get_child(transform, index, null) orelse continue;
                    const name = objectName(child);
                    if (std.mem.eql(u16, name, fixed_rule)) return true;
                    for (rule_names) |rule| {
                        if (!std.mem.eql(u16, name, rule)) continue;
                        // Every child of a text label in the UI is a RectTransform.
                        var low: [2]f32 = undefined;
                        var high: [2]f32 = undefined;
                        anchor_min(child, &low, null);
                        anchor_max(child, &high, null);
                        if (high[1] - low[1] > 0.5) return true;
                    }
                }
                return false;
            }
        };

        /// The current objective under a quest's name in the tracker. Its label wraps, but in
        /// the tracker on the main screen nothing limits its width, so a long English
        /// objective runs on one line far past the tracker. While English is shown and the
        /// text is wider than the tracker, the label's layout width is set to the width the
        /// quest list's own objective label has, so it wraps onto further lines; otherwise,
        /// and in Japanese, it is unlimited again. The quest list's label has that width from
        /// its layout file and is left alone: the width set here differs from it by a pixel,
        /// which tells the two apart.
        const Objective = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            const label_name = utf16("textTarget");
            const parent_name = utf16("buttonTaskInfo");
            const width: f32 = 371;
            const unlimited: f32 = -1;
            const shortest = 24; // shorter text always fits
            const preferred_width_offset = 0x34; // LayoutElement.m_PreferredWidth

            fn apply(label: *anyopaque, text: ?*anyopaque) void {
                const string: *String = @ptrCast(@alignCast(text orelse return));
                const english_shown = @import("jp_language.zig").isEnglish();
                if (english_shown and string.slice().len < shortest) {
                    // Short text: only a label this code widened needs its width back.
                    if (!isMarked(label)) return;
                } else if (!english_shown and string.slice().len < shortest) return;
                if (!std.mem.eql(u16, objectName(label), label_name)) return;
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const parent = get_parent(get_transform(label, null) orelse return, null) orelse return;
                if (!std.mem.eql(u16, objectName(parent), parent_name)) return;
                const element = layoutElement(label) orelse return;
                const field: *align(1) const f32 = @ptrFromInt(@intFromPtr(element) + preferred_width_offset);
                const current = field.*;
                if (current != unlimited and current != width) return; // the quest list's own width
                const preferred: *const fn (*anyopaque, ?*anyopaque) callconv(.c) f32 = @ptrFromInt(base + 0xcfe52b0); // TMP_Text.get_preferredWidth
                const wanted = if (english_shown and preferred(label, null) > width) width else unlimited;
                if (wanted == current) return;
                for (&marked) |*address| {
                    if (address.* == @intFromPtr(label)) address.* = 0;
                }
                if (wanted == width) {
                    for (&marked) |*address| if (address.* == 0) {
                        address.* = @intFromPtr(label);
                        break;
                    };
                }
                const set_preferred: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xd3f9150); // LayoutElement.set_preferredWidth
                set_preferred(element, wanted, null);
            }

            /// Labels last widened, by address, so short text skips the name lookups.
            var marked: [8]usize = @splat(0);
            fn isMarked(label: *anyopaque) bool {
                for (marked) |address| if (address == @intFromPtr(label)) return true;
                return false;
            }

            fn layoutElement(label: *anyopaque) ?*anyopaque {
                const get_game_object: GetterFn = @ptrFromInt(base + 0xd0dcab0); // Component.get_gameObject
                const component_count: *const fn (*anyopaque, ?*anyopaque) callconv(.c) i32 = @ptrFromInt(base + ToggleStatus.component_count_rva);
                const component_at_index: *const fn (*anyopaque, i32, ?*anyopaque) callconv(.c) ?*anyopaque = @ptrFromInt(base + ToggleStatus.component_at_index_rva);
                const class_name: *const fn (*const anyopaque) callconv(.c) [*:0]const u8 = @ptrCast(winapi.GetProcAddress(@ptrFromInt(base), "il2cpp_class_get_name") orelse return null);
                const object = get_game_object(label, null) orelse return null;
                const count = component_count(object, null);
                var index: i32 = 0;
                while (index < count and index < 12) : (index += 1) {
                    const component = component_at_index(object, index, null) orelse continue;
                    const class = @as(*const ?*const anyopaque, @ptrCast(@alignCast(component))).* orelse continue;
                    if (std.mem.eql(u8, std.mem.span(class_name(class)), "LayoutElement")) return component;
                }
                return null;
            }
        };

        /// The description on the page for buying an outfit or mount. It sits in a window about
        /// four lines high that cuts off the rest, but its own box is taller than the window,
        /// so the text engine's auto-sizing finds room for a fifth line and does not shrink it.
        /// While English is shown the size is chosen here instead: the largest, in steps down to
        /// 60% of the label's size, at which the text is no taller than the window. In Japanese
        /// the label's size is given back.
        const PanelFit = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            const label_name = utf16("txtDesc");
            const window_name = utf16("viewportDesc");
            const normal: f32 = 24; // the label's size in its layout file
            const smallest = 0.6;
            const Rect = extern struct { x: f32, y: f32, width: f32, height: f32 };
            const Size = extern struct { width: f32, height: f32 };

            fn apply(label: *anyopaque, shown: ?*anyopaque) void {
                const text = shown orelse return;
                const string: *String = @ptrCast(@alignCast(text));
                if (string.slice().len < 40) return; // a short text is never too tall
                if (!std.mem.eql(u16, objectName(label), label_name)) return;
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const transform = get_transform(label, null) orelse return;
                const window = get_parent(transform, null) orelse return;
                if (!std.mem.eql(u16, objectName(window), window_name)) return;
                const set_font_size: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe61b0); // TMP_Text.set_fontSize
                const set_auto: *const fn (*anyopaque, bool, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe5c90); // TMP_Text.set_enableAutoSizing
                set_auto(label, false, null);
                if (!@import("jp_language.zig").isEnglish()) {
                    set_font_size(label, normal, null);
                    return;
                }
                const get_rect: *const fn (*anyopaque, *Rect, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xd0fe200); // RectTransform.get_rect_Injected
                const preferred: *const fn (*anyopaque, *anyopaque, f32, f32, ?*anyopaque) callconv(.c) Size = @ptrFromInt(base + 0xcfd18c0); // TMP_Text.GetPreferredValues(string, float, float)
                var box: Rect = undefined;
                var room: Rect = undefined;
                get_rect(transform, &box, null);
                get_rect(window, &room, null);
                if (!(box.width > 1) or !(room.height > 1)) return;
                var size = normal;
                var step: usize = 0;
                while (step < 12) : (step += 1) {
                    set_font_size(label, size, null);
                    const needed = preferred(label, text, box.width, 0, null).height;
                    if (!(needed > room.height) or size <= normal * smallest) break;
                    size = @max(normal * smallest, size - 1);
                }
            }
        };

        /// A Kibo's tags on its card in Kibo Fight ("Melee", "Support"): pills of a fixed width,
        /// lined up side by side, with an icon just left of the word. The width suits two
        /// Japanese characters; an English word runs under the next pill's icon. While English
        /// is shown a pill is made as wide as its word and icon need, so the row spaces itself;
        /// in Japanese it gets its width back.
        const TagPill = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            const label_name = utf16("tagName");
            /// `largest` is the largest font size of the kind's word; `icon_room` is what a pill
            /// needs beyond its word for the icon, given how far left of the word it sits.
            const Kind = struct { prefix: []const u16, largest: f32, width: f32, icon_room: f32 };
            // Longer prefix first: the arena's pill name begins with the card's. The card's
            // pill comes in two sizes, told apart by font size: small on an arena card, large
            // on the Kibo Fight start page.
            const kinds = [_]Kind{
                .{ .prefix = utf16("cellKiBoDuelTagCS"), .largest = 22, .width = 79, .icon_room = 38 },
                .{ .prefix = utf16("cellKiBoDuelTag"), .largest = 14, .width = 55, .icon_room = 14 },
                .{ .prefix = utf16("cellKiBoDuelTag"), .largest = 22, .width = 79, .icon_room = 40 },
            };
            const largest_size: f32 = 22;
            const english_scale: f32 = 0.88;
            const Size = extern struct { x: f32, y: f32 };

            fn apply(label: *anyopaque, shown: ?*anyopaque) void {
                const string: *String = @ptrCast(@alignCast(shown orelse return));
                const length = string.slice().len;
                if (length == 0 or length > 16) return;
                const size = @as(*align(1) const f32, @ptrFromInt(@intFromPtr(label) + TabName.base_size_offset)).*;
                if (!(size <= largest_size)) return;
                if (!std.mem.eql(u16, objectName(label), label_name)) return;
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const pill = get_parent(get_transform(label, null) orelse return, null) orelse return;
                const name = objectName(pill);
                const kind = for (kinds) |kind| {
                    if (size <= kind.largest and std.mem.startsWith(u16, name, kind.prefix)) break kind;
                } else return;
                // English words are set a little smaller than the Japanese, so that a card's
                // row of tags fits its width; Japanese gets its size back.
                const set_font_size: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe61b0); // TMP_Text.set_fontSize
                const english_size = kind.largest * english_scale;
                if (@import("jp_language.zig").isEnglish()) {
                    if (size > english_size) set_font_size(label, english_size, null);
                } else if (size == english_size) set_font_size(label, kind.largest, null);
                const get_size: *const fn (*anyopaque, *Size, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xd0fe2a0); // RectTransform.get_sizeDelta_Injected
                const set_size: *const fn (*anyopaque, *const Size, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xd0fec60); // RectTransform.set_sizeDelta_Injected
                var current: Size = undefined;
                get_size(pill, &current, null);
                var wanted = kind.width;
                if (@import("jp_language.zig").isEnglish()) {
                    const preferred: *const fn (*anyopaque, ?*anyopaque) callconv(.c) f32 = @ptrFromInt(base + 0xcfe52b0); // TMP_Text.get_preferredWidth
                    wanted = @max(kind.width, @ceil(preferred(label, null) + kind.icon_room));
                }
                if (current.x == wanted) return;
                set_size(pill, &.{ .x = wanted, .y = current.y }, null);
            }
        };

        /// Japanese that needs different English depending on where it is shown. The catalog
        /// holds one English per text, so these are told apart by the label that shows them:
        /// an object named `ancestor` at most `depth` levels above the label.
        ///
        /// The text reaches a label in either of two forms: the Japanese, or the catalog's
        /// English for it when the game fetched it from a table first (the table hook has
        /// already translated it, and knows nothing of the label). Both are recognised.
        const Placed = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            /// `ancestor_at`, if given, is where the ancestor is moved (its anchored position)
            /// while the English is shown.
            const Entry = struct { source: []const u16, ancestor: []const u16, english: []const u16, ancestor_at: ?[2]f32 = null };
            const entries = init: {
                @setEvalBranchQuota(40000); // the literals are converted at compile time
                break :init [_]Entry{
                    // The verb on the equip buttons of the Anima and gear pages (static text
                    // 642817A2, on `btn_equip/animroot/text`), a character's outfits (6F912673,
                    // on `btn_equip/animroot/bg/sorting/text`) and a Kibo's outfits (6F912673,
                    // on `wearBtn/animroot/text`). Everywhere else it is the noun, "Equipment",
                    // which is what the catalog holds.
                    .{ .source = utf16("装備"), .ancestor = utf16("btn_equip"), .english = utf16("Equip") },
                    .{ .source = utf16("装備"), .ancestor = utf16("wearBtn"), .english = utf16("Equip") },
                    // Captions that sit at a fixed distance before their value, with room for
                    // two Japanese characters: a Kibo's mount speed, inside its pill, and its
                    // height. The English word is set smaller so it ends before the number.
                    // These labels have rich text off; `find` turns it on for a tagged entry.
                    .{ .source = utf16("速度"), .ancestor = utf16("imgBgSpeed"), .english = utf16("<size=85%>Speed</size>") },
                    .{ .source = utf16("身長"), .ancestor = utf16("Panel_height"), .english = utf16("<size=85%>Height</size>") },
                    .{ .source = utf16("身長："), .ancestor = utf16("Panel_height"), .english = utf16("<size=85%>Height</size>") },
                    // The caption before a Kibo's body size, in a box three characters wide,
                    // where "Body Type:" wraps onto a second line.
                    .{ .source = utf16("体型："), .ancestor = utf16("Panel_bodyShape"), .english = utf16("Body:") },
                    // A Kibo's growth stage, in a pill centred on a slot 91 wide after its type
                    // tags. A pill wider than the slot and the gap beside it covers the last tag.
                    .{ .source = utf16("幼体期"), .ancestor = utf16("stage"), .english = utf16("Juvenile") },
                    .{ .source = utf16("幼年期"), .ancestor = utf16("stage"), .english = utf16("Juvenile") },
                    .{ .source = utf16("成長期"), .ancestor = utf16("stage"), .english = utf16("Growing") },
                    .{ .source = utf16("成熟期"), .ancestor = utf16("stage"), .english = utf16("Mature") },
                    .{ .source = utf16("成体期"), .ancestor = utf16("stage"), .english = utf16("Adult") },
                    // A Kibo's profile in the Kibo catalogue (modulePetCatalogDetailInfo). Its
                    // class, stage and height share a strip whose background draws dividers
                    // between them, sized to Japanese: "Juvenile Stage" fills the stage's
                    // space up to both dividers, so the stage is named alone. The caption
                    // before the drops sits in a box 158 wide that wraps "Dropped Materials".
                    // Its height's caption is a label of its own right before the number. The
                    // height (`layout_hightText`, centred at 240, 38) is set apart past the end
                    // of the strip, which leaves an empty space after the second divider (98 to
                    // 300); it is centred in that space instead, at the level of the class and
                    // stage, whose text is smaller than the number.
                    .{ .source = utf16("幼体期"), .ancestor = utf16("modulePetCatalogRaceInfo"), .english = utf16("Juvenile") },
                    .{ .source = utf16("幼年期"), .ancestor = utf16("modulePetCatalogRaceInfo"), .english = utf16("Juvenile") },
                    .{ .source = utf16("成長期"), .ancestor = utf16("modulePetCatalogRaceInfo"), .english = utf16("Growing") },
                    .{ .source = utf16("成熟期"), .ancestor = utf16("modulePetCatalogRaceInfo"), .english = utf16("Mature") },
                    .{ .source = utf16("成体期"), .ancestor = utf16("modulePetCatalogRaceInfo"), .english = utf16("Adult") },
                    .{ .source = utf16("ドロップ素材"), .ancestor = utf16("modulePetCatalogDropInfo"), .english = utf16("Drops") },
                    .{ .source = utf16("身長："), .ancestor = utf16("layout_hightText"), .english = utf16("Height:<space=0.3em>"), .ancestor_at = .{ 199, 43 } },
                    // The pill over an event's banner on the Events page: a caption and the
                    // date beside it, two labels 2 apart, which is enough between Japanese
                    // characters and leaves "DeadlineAlways Available" in English. Space at
                    // the end of a label is not counted in its width, so the gap is put at
                    // the start of the date.
                    .{ .source = utf16("期限"), .ancestor = utf16("imgBgInfo"), .english = utf16("Deadline:") },
                    .{ .source = utf16("常時解放"), .ancestor = utf16("imgBgInfo"), .english = utf16(" Always Available") },
                    // The pill on an outfit's banner in the shop (`node/Interaction`
                    // in moduleShopRecommendFurniture, static text 70CEB8FD): 136 wide, set by
                    // the banner's animation, where "Exclusive Performance" runs over its ends.
                    .{ .source = utf16("固有演出"), .ancestor = utf16("Interaction"), .english = utf16("Exclusive Show") },
                    // The button on an event page that takes the player to the event's tasks
                    // (`statusRoot/btn_goto/txt_name` in moduleActivityCommon, word
                    // ui_gameevents_gotosee). The game shows a word that elsewhere means
                    // "Confirm"; which of these it is has not been seen, so all are listed.
                    .{ .source = utf16("確認"), .ancestor = utf16("statusRoot"), .english = utf16("Go") },
                    .{ .source = utf16("確認する"), .ancestor = utf16("statusRoot"), .english = utf16("Go") },
                    .{ .source = utf16("確定"), .ancestor = utf16("statusRoot"), .english = utf16("Go") },
                    // The Messenger Contract's buff time: a caption, then a number and a unit
                    // for each of days, hours, minutes and seconds, all separate labels side
                    // by side with no gap. Space at the end of a label is not counted in its
                    // width, so a gap is kept by an invisible full stop after it.
                    .{ .source = utf16("取引所のバフ継続時間："), .ancestor = utf16("go_remainTimeBuffTip"), .english = utf16("Trading Post buff duration: <alpha=#00>.") },
                    .{ .source = utf16("日"), .ancestor = utf16("day"), .english = utf16(" days <alpha=#00>.") },
                    .{ .source = utf16("時間"), .ancestor = utf16("hour"), .english = utf16(" hr <alpha=#00>.") },
                    .{ .source = utf16("時"), .ancestor = utf16("hour"), .english = utf16(" hr <alpha=#00>.") },
                    .{ .source = utf16("分"), .ancestor = utf16("minute"), .english = utf16(" min <alpha=#00>.") },
                    .{ .source = utf16("秒"), .ancestor = utf16("second"), .english = utf16(" sec") },
                    // "/month" after the contract's price: a label centred just right of the
                    // price, wide enough for "/月", which "/month" runs back over.
                    .{ .source = utf16("／月"), .ancestor = utf16("txt_price"), .english = utf16("/mo") },
                    .{ .source = utf16("/月"), .ancestor = utf16("txt_price"), .english = utf16("/mo") },
                    // The recommended element on the Kibo Fight start page, in a row of fixed
                    // width with the recommended level, which "Recommended Element:" overfills.
                    .{ .source = utf16("推奨属性："), .ancestor = utf16("moduleRecElement"), .english = utf16("Rec. Element:") },
                    // A Kibo farm station's details. The requirements caption is a box 88 wide,
                    // over the requirement tags; `TabName` keeps the word on one line.
                    .{ .source = utf16("派遣条件"), .ancestor = utf16("conditionContent"), .english = utf16("Requirements") },
                    // The caption over the recommended Kibo, which has a "Tap to track" pill
                    // 35 right of its centre.
                    .{ .source = utf16("おすすめ"), .ancestor = utf16("notDispatchPart"), .english = utf16("Top Picks") },
                    // "To be continued" (未完待続) at the end of the story so far: four boxes
                    // one character each, 51-61 wide, in a title 233 wide (`board/title/txt01`
                    // to `txt04` in pageStoryEnd). The second box shows 完了, which elsewhere is
                    // "Complete", so no word per box reads right. That box shows the whole
                    // phrase on one line and the others are blank. It is centred 25 left of the
                    // title's centre; a space of twice that before the text, at the start of
                    // the line, puts the phrase in the middle.
                    .{ .source = utf16("未"), .ancestor = utf16("pageStoryEnd"), .english = utf16("") },
                    .{ .source = utf16("完了"), .ancestor = utf16("pageStoryEnd"), .english = utf16("<size=48><space=1.04em><nobr>To Be Continued</nobr></size>") },
                    .{ .source = utf16("待"), .ancestor = utf16("pageStoryEnd"), .english = utf16("") },
                    .{ .source = utf16("続"), .ancestor = utf16("pageStoryEnd"), .english = utf16("") },
                    // The stamp on a fully explored area's panel on the map: four boxes 16 wide
                    // along an arc, one character each, reading 完了 / 成 / 探 / 索
                    // (`active_finishImg/TextRoot/11` to `14` in moduleMapExplorePanel). One
                    // letter each, as the Japanese has one character each.
                    .{ .source = utf16("完了"), .ancestor = utf16("active_finishImg"), .english = utf16("D") },
                    .{ .source = utf16("成"), .ancestor = utf16("active_finishImg"), .english = utf16("O") },
                    .{ .source = utf16("探"), .ancestor = utf16("active_finishImg"), .english = utf16("N") },
                    .{ .source = utf16("索"), .ancestor = utf16("active_finishImg"), .english = utf16("E") },
                };
            };
            /// Levels above a label searched for its ancestor: the outfit button's label is 4 down.
            const depth = 4;

            /// Whether `name` is `ancestor`, or an instance of it named with a "(Clone)" suffix.
            fn named(name: []const u16, ancestor: []const u16) bool {
                const clone = utf16("(Clone)");
                if (name.len == ancestor.len + clone.len and std.mem.endsWith(u16, name, clone))
                    return std.mem.startsWith(u16, name, ancestor);
                return std.mem.eql(u16, name, ancestor);
            }

            /// Whether `text` is the entry's Japanese or what the catalog turns that into.
            fn shows(entry: Entry, text: []const u16) bool {
                if (std.mem.eql(u16, text, entry.source)) return true;
                const general = english.lookup(entry.source) orelse return false;
                return std.mem.eql(u8, std.mem.sliceAsBytes(text), std.mem.sliceAsBytes(general));
            }

            fn find(label: *anyopaque, source: []const u16) ?[]const u16 {
                // Every entry so far is a short label, or the catalog's English for one ("Exclusive
                // Performance"); longer text is not worth the lookups.
                if (source.len > 24) return null;
                for (entries) |entry| {
                    if (!shows(entry, source)) continue;
                    const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                    const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                    var object = get_transform(label, null) orelse return null;
                    for (0..depth) |_| {
                        object = get_parent(object, null) orelse break;
                        if (named(objectName(object), entry.ancestor)) {
                            if (std.mem.indexOfScalar(u16, entry.english, '<') != null) {
                                const set_rich_text: *const fn (*anyopaque, bool, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe6bd0);
                                set_rich_text(label, true, null); // TMP_Text.set_richText
                            }
                            if (entry.ancestor_at) |position| {
                                const Vector2 = extern struct { x: f32, y: f32 };
                                const set_position: *const fn (*anyopaque, Vector2, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xd0fe650);
                                set_position(object, .{ .x = position[0], .y = position[1] }, null); // RectTransform.set_anchoredPosition
                            }
                            return entry.english;
                        }
                    }
                }
                return null;
            }
        };

        fn isSettingsToggleOff(component: *anyopaque, comptime is_caption: bool) bool {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
            const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
            var parent = get_transform(component, null) orelse return false;
            if (is_caption) parent = get_parent(parent, null) orelse return false;
            for ([_][]const u16{ utf16("ToggleOFF"), utf16("type3"), utf16("Background") }) |expected| {
                if (!std.mem.eql(u16, objectName(parent), expected)) return false;
                parent = get_parent(parent, null) orelse return false;
            }
            const prefab = objectName(parent);
            if (std.mem.eql(u16, prefab, utf16("moduleSetItem_ToggleButton")) or
                std.mem.eql(u16, prefab, utf16("moduleSetItem_ToggleButton(Clone)")))
                return true;
            // The Settings row renames the mounted module to Toggle.
            if (!std.mem.eql(u16, prefab, utf16("Toggle"))) return false;
            for ([_][]const u16{ utf16("module"), utf16("visualContent") }) |expected| {
                parent = get_parent(parent, null) orelse return false;
                if (!std.mem.eql(u16, objectName(parent), expected)) return false;
            }
            const row = get_parent(parent, null) orelse return false;
            const row_name = objectName(row);
            return std.mem.eql(u16, row_name, utf16("cellSetItemNew(Clone)")) or
                std.mem.eql(u16, row_name, utf16("cellSetItemNew"));
        }

        /// The client's test-build notice: one label along the bottom of the screen, shown for
        /// as long as the server leaves that system open. It is translated through the
        /// catalog like any other text. The game sets the label once, so the F9 switch would
        /// never reach it: the label is remembered and rewritten when the language changes.
        ///
        /// A launcher can have a mark of its own shown in its place (`notice_mark`): then
        /// English shows the mark, restyled by `Mark`, and with Japanese on the label is
        /// blank.
        const Notice = struct {
            const sources = blk: {
                @setEvalBranchQuota(20_000); // the literals are converted at compile time
                const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
                break :blk [_][]const u16{
                    // Set by the game's watermark script.
                    utf16("データ削除を伴うクローズドβテスト版のため、最終的な品質を表すものではありません。"),
                    // The layout's own text, shown until the script runs.
                    utf16("テスト終了後にデータが削除されるクローズドβテスト版のため、最終的な品質を表すものではありません。"),
                };
            };
            const nothing = [_]u16{0};
            var gchandle_new: ?*const fn (*anyopaque, bool) callconv(.c) u32 = null;
            var gchandle_get_target: *const fn (u32) callconv(.c) ?*anyopaque = undefined;
            var gchandle_free: *const fn (u32) callconv(.c) void = undefined;
            var handle: u32 = 0;
            var setter_index: usize = 0;
            var source_index: usize = 0;
            var english_shown = true;

            /// The catalog's English for each of `sources`, looked up once.
            var shown: [sources.len]?[]const u8 = @splat(null);
            var shown_ready = false;

            /// Which of `sources` the managed string is, if either. The game's script takes
            /// the notice from a table, so with English on it arrives already translated by
            /// the table hook: the English form is recognised as well as the Japanese.
            fn find(raw: ?*anyopaque) ?usize {
                const text: *String = @ptrCast(@alignCast(raw orelse return null));
                const slice = text.slice();
                if (slice.len == 0) return null;
                if (!shown_ready) {
                    shown_ready = true;
                    for (sources, 0..) |source, i| {
                        if (english.lookupNative(source) orelse english.lookup(source)) |form| shown[i] = std.mem.sliceAsBytes(form);
                    }
                }
                for (sources, 0..) |source, i| {
                    if (std.mem.eql(u16, slice, source)) return i;
                    if (shown[i]) |form| if (std.mem.eql(u8, std.mem.sliceAsBytes(slice), form)) return i;
                }
                if (notice_mark != null and std.mem.eql(u16, slice, notice_mark_text)) return 0;
                return null;
            }

            fn blank() *anyopaque {
                return @ptrCast(String.fromUtf16(nothing[0..0]));
            }

            /// What the label shows for `sources[index]` in the given language.
            fn display(index: usize, in_english: bool) *anyopaque {
                const source = sources[index];
                if (notice_mark != null) return if (in_english) @ptrCast(String.fromUtf16(notice_mark_text)) else blank();
                if (!in_english) return @ptrCast(String.fromUtf16(source));
                return @ptrCast(String.fromUtf16(english.lookupNative(source) orelse english.lookup(source) orelse source));
            }

            fn forget() void {
                if (handle != 0) gchandle_free(handle);
                handle = 0;
            }

            /// A launcher's mark is a few words, not a sentence, and is shown in the bottom
            /// right corner at its own size and letter spacing. The game lays the label out
            /// for its sentence, at the bottom left beside the UID (`testingWaterMark/
            /// markIdText` in the UI root: a box anchored bottom left, the label hanging off
            /// its left edge, 18 units high with letters drawn together). Both are
            /// re-anchored to the right. A label that is not that one is left as it is.
            const Mark = struct {
                const Vector2 = extern struct { x: f32, y: f32 };
                const RectFn = *const fn (*anyopaque, Vector2, ?*anyopaque) callconv(.c) void;
                const FloatFn = *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void;
                const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;

                fn place(rect: *anyopaque, anchor: Vector2, position: Vector2) void {
                    const set_anchor_min: RectFn = @ptrFromInt(base + 0xd0fe4e0);
                    const set_anchor_max: RectFn = @ptrFromInt(base + 0xd0fe450);
                    const set_pivot: RectFn = @ptrFromInt(base + 0xd0fec20);
                    const set_position: RectFn = @ptrFromInt(base + 0xd0fe650);
                    set_anchor_min(rect, anchor, null); // RectTransform.set_anchorMin
                    set_anchor_max(rect, anchor, null); // RectTransform.set_anchorMax
                    set_pivot(rect, anchor, null); // RectTransform.set_pivot
                    set_position(rect, position, null); // RectTransform.set_anchoredPosition
                }

                fn apply(label: *anyopaque) void {
                    const mark = notice_mark orelse return;
                    const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                    const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                    if (!std.mem.eql(u16, objectName(label), utf16("markIdText"))) return;
                    const rect = get_transform(label, null) orelse return;
                    const box = get_parent(rect, null) orelse return;
                    if (!std.mem.eql(u16, objectName(box), utf16("testingWaterMark"))) return;
                    place(box, .{ .x = 1, .y = 0 }, .{ .x = -mark.from_right, .y = mark.from_bottom });
                    place(rect, .{ .x = 1, .y = 0.5 }, .{ .x = 0, .y = 0 });
                    const set_font_size: FloatFn = @ptrFromInt(base + 0xcfe61b0);
                    const set_spacing: FloatFn = @ptrFromInt(base + 0xcfe5ab0);
                    set_font_size(label, mark.font_size, null); // TMP_Text.set_fontSize
                    set_spacing(label, mark.letter_spacing, null); // TMP_Text.set_characterSpacing
                }
            };

            /// Called when the game sets the notice on `label` through setter `index`.
            fn remember(label: *anyopaque, index: usize, source: usize) void {
                if (index == 1 or index == 3) Mark.apply(label); // the TMP_Text setters
                const new = gchandle_new orelse return;
                forget();
                handle = new(label, false);
                setter_index = index;
                source_index = source;
                english_shown = @import("jp_language.zig").isEnglish();
            }

            /// Rewrites the remembered label after the language was switched. Main thread only.
            fn sync() void {
                if (handle == 0) return;
                const english_now = @import("jp_language.zig").isEnglish();
                if (english_now == english_shown) return;
                english_shown = english_now;
                const label = gchandle_get_target(handle) orelse return forget();
                // A destroyed Unity object keeps its managed shell, with a null native pointer.
                const native: *const usize = @ptrFromInt(@intFromPtr(label) + 0x10);
                if (native.* == 0) return forget();
                const replacement = display(source_index, english_now);
                inline for (0..setter_rvas.len) |i| {
                    if (i == setter_index) {
                        const setter: SetterFn = @ptrCast(Setter(i).original.?);
                        setter(label, replacement, null);
                    }
                }
            }

            fn init(module: *winapi.HMODULE) void {
                gchandle_get_target = @ptrCast(winapi.GetProcAddress(module, "il2cpp_gchandle_get_target") orelse return);
                gchandle_free = @ptrCast(winapi.GetProcAddress(module, "il2cpp_gchandle_free") orelse return);
                gchandle_new = @ptrCast(winapi.GetProcAddress(module, "il2cpp_gchandle_new") orelse return);
            }
        };

        fn translated(this: *anyopaque, raw: ?*anyopaque) ?*anyopaque {
            const text: *String = @ptrCast(@alignCast(raw orelse return null));
            if (jp and !@import("jp_language.zig").isEnglish()) {
                if (notice_mark != null and Notice.find(raw) != null) return Notice.blank();
                return raw;
            }
            if (jp and notice_mark != null) {
                if (Notice.find(raw)) |index| {
                    // Already the mark: a new string here would make the label redraw without end.
                    if (std.mem.eql(u16, text.slice(), notice_mark_text)) return raw;
                    return Notice.display(index, true);
                }
            }
            const source = text.slice();
            if (jp and english.isCloseLabel(source)) {
                const replacement = english.closeLabel(isSettingsToggleOff(this, true));
                return if (std.mem.eql(u16, source, replacement)) raw else @ptrCast(String.fromUtf16(replacement));
            }
            if (jp) {
                // A birthday, which the game fills into its template as plain numbers ("1/7").
                var date: [256]u16 = undefined;
                if (english.padDate(source, &date)) |replacement| return @ptrCast(String.fromUtf16(replacement));
            }
            if (jp) if (Placed.find(this, source)) |replacement| return @ptrCast(String.fromUtf16(replacement));
            if (english.lookupNative(source)) |replacement| return @ptrCast(String.fromUtf16(replacement));
            if (jp) {
                var composed: [1024]u16 = undefined;
                if (english.compose(source, &composed)) |replacement| return @ptrCast(String.fromUtf16(replacement));
                // A choice button's text, already English, as the game split it.
                if (source.len > 16 and source[15] == '\n' and
                    std.mem.eql(u16, objectName(this), std.unicode.utf8ToUtf16LeStringLiteral("txt_content")))
                {
                    if (english.rejoinChoice(source, &composed)) |replacement| return @ptrCast(String.fromUtf16(replacement));
                }
            }
            recordMissing(source);
            return raw;
        }

        /// `shown` as a TextMeshPro label should get it while English is shown: the same string,
        /// or a copy that breaks lines where English does (jp_line_breaks.zig). Only the text
        /// engine is given the copy; everything here that reads the text keeps `shown`.
        fn lineBreaks(shown: ?*anyopaque) ?*anyopaque {
            const line_breaks = @import("jp_line_breaks.zig");
            const string: *String = @ptrCast(@alignCast(shown orelse return null));
            if (!@import("jp_language.zig").isEnglish() or !line_breaks.needed(string.slice())) return shown;
            const copy = String.fromUtf16(string.slice());
            line_breaks.fix(@constCast(copy.slice()));
            return @ptrCast(copy);
        }

        /// The spoken line in a story scene is an LHyperText, and once a line is shown in
        /// English nothing in the game sets it again: the label ignores the same line set
        /// again, and does not set its text when it is shown again. After a switch to Japanese
        /// the line stayed English (while `Larger` gave it back its Japanese size), so opening
        /// and closing the backlog no longer showed it in Japanese. When such a label is set or
        /// shown with Japanese on and still shows English, its Japanese is put back:
        /// - the Japanese its English was made from, kept here when a hook translated it;
        /// - otherwise, for English the game read from a table and keeps itself (as the line
        ///   is once `Larger` has resized it), the table's Japanese, read again by
        ///   `table_japanese` (jp_table_memory.zig).
        const StoryLine = struct {
            const longest = 1024;
            const Kept = struct { label: usize = 0, english: u64 = 0, length: usize = 0, source: [longest]u16 = undefined };
            var kept: [4]Kept = @splat(.{});
            var next_kept: usize = 0;

            fn hashOf(text: []const u16) u64 {
                return std.hash.Fnv1a_64.hash(std.mem.sliceAsBytes(text));
            }

            /// `source` is what the game set on a label and `shown` the English put in its place.
            fn remember(label: *anyopaque, source: ?*anyopaque, shown: ?*anyopaque) void {
                if (source == null or shown == null or source == shown) return;
                if (!@import("jp_language.zig").isEnglish()) return;
                if (!Larger.isStoryClass(label)) return;
                const from: *String = @ptrCast(@alignCast(source.?));
                const to: *String = @ptrCast(@alignCast(shown.?));
                const length = from.slice().len;
                if (length == 0 or length > longest) return;
                const address = @intFromPtr(label);
                const slot = for (&kept) |*entry| {
                    if (entry.label == address) break entry;
                } else blk: {
                    const entry = &kept[next_kept];
                    next_kept = (next_kept + 1) % kept.len;
                    break :blk entry;
                };
                slot.label = address;
                slot.english = hashOf(to.slice());
                slot.length = length;
                @memcpy(slot.source[0..length], from.slice());
            }

            /// The Japanese for a story label showing `shown` with Japanese on, or null.
            fn japanese(label: *anyopaque, shown: ?*anyopaque) ?*anyopaque {
                if (@import("jp_language.zig").isEnglish()) return null;
                const current: *String = @ptrCast(@alignCast(shown orelse return null));
                const text = current.slice();
                if (text.len == 0) return null;
                // Japanese, or something else the patch did not make.
                for (text) |unit| if (unit >= 0x2e80) return null;
                if (!Larger.isStoryClass(label)) return null;
                const address = @intFromPtr(label);
                const hash = hashOf(text);
                for (&kept) |*entry| {
                    if (entry.label == address and entry.english == hash)
                        return @ptrCast(String.fromUtf16(entry.source[0..entry.length]));
                }
                const find = table_japanese orelse return null;
                var buffer: [longest]u16 = undefined;
                const line = find(text, &buffer) orelse return null;
                return @ptrCast(String.fromUtf16(line));
            }
        };

        /// Labels whose box grows with their text, centred off to one side of a panel: a long
        /// English text runs past the panel's edge. While English is shown such a label is
        /// shrunk, to 60% of its size at most, until its text is no wider than `widest`; in
        /// Japanese it gets its size back.
        const WidthFit = struct {
            const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
            const Label = struct {
                name: []const u16,
                parent: []const u16,
                size: f32,
                widest: f32,
                /// Text this short fits the label at its full size.
                short: usize = 18,
                /// Whether to measure the text while the label is not switched on. Measuring
                /// English there can fail inside the engine (see `PreferredWidth`), so a label
                /// that may be filled before it is shown gets an estimate instead.
                measure_hidden: bool = true,
            };
            const labels = blk: {
                @setEvalBranchQuota(4_000); // the names are converted at compile time
                break :blk [_]Label{
                    // The building's name over a Kibo farm station's details ("~Resonance Stone
                    // Pedestal Dispatch~"), centred 203 left of the panel's centre, 388 from its edge.
                    .{ .name = utf16("txt_name"), .parent = utf16("status"), .size = 32, .widest = 340 },
                    // What a Kibo farm station is doing ("Precision Dispatch..."), between two
                    // stars over the station on the farm map: a box 160 wide that wraps, with
                    // the Kibo's work bonus right under it, so a second line lands on that.
                    .{ .name = utf16("txt_work"), .parent = utf16("img_bg"), .size = 22, .widest = 160, .short = 10, .measure_hidden = false },
                };
            };
            const smallest = 0.6;
            const Size = extern struct { width: f32, height: f32 };
            /// The labels shrunk here, to give their size back. A farm map shows one status
            /// label for each station.
            var shrunk: [32]usize = @splat(0);
            var next_shrunk: usize = 0;

            /// Whether the label's object is switched on, with everything above it.
            fn shownNow(label: *anyopaque) bool {
                const game_object: GetterFn = @ptrFromInt(base + PreferredWidth.game_object_rva);
                const active: *const fn (*anyopaque, ?*anyopaque) callconv(.c) bool = @ptrFromInt(base + PreferredWidth.active_in_hierarchy_rva);
                return active(game_object(label, null) orelse return false, null);
            }

            fn apply(label: *anyopaque, shown: ?*anyopaque) void {
                const string: *String = @ptrCast(@alignCast(shown orelse return));
                const address = @intFromPtr(label);
                const size = @as(*align(1) const f32, @ptrFromInt(address + Fit.font_size_offset)).*;
                const english_shown = @import("jp_language.zig").isEnglish();
                const slot = std.mem.indexOfScalar(usize, &shrunk, address);
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const entry = for (labels) |entry| {
                    // Only a label at its own size with a long English text, or one shrunk here.
                    if (slot == null and (size != entry.size or !english_shown or string.slice().len <= entry.short)) continue;
                    if (!std.mem.eql(u16, objectName(label), entry.name)) continue;
                    const parent = get_parent(get_transform(label, null) orelse return, null) orelse return;
                    if (std.mem.eql(u16, objectName(parent), entry.parent)) break entry;
                } else return;
                const set_font_size: *const fn (*anyopaque, f32, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xcfe61b0); // TMP_Text.set_fontSize
                if (slot) |i| {
                    shrunk[i] = 0;
                    set_font_size(label, entry.size, null);
                }
                if (!english_shown) return;
                const preferred: *const fn (*anyopaque, *anyopaque, f32, f32, ?*anyopaque) callconv(.c) Size = @ptrFromInt(base + 0xcfd18c0); // TMP_Text.GetPreferredValues(string, float, float)
                const width = if (entry.measure_hidden or shownNow(label))
                    preferred(label, shown.?, 100000, 0, null).width
                else
                    @as(f32, @floatFromInt(string.slice().len)) * entry.size * 0.5;
                if (!(width > entry.widest)) return;
                set_font_size(label, @max(entry.size * smallest, @floor(entry.size * entry.widest / width)), null);
                shrunk[next_shrunk] = address;
                next_shrunk = (next_shrunk + 1) % shrunk.len;
            }
        };

        fn Setter(comptime index: usize) type {
            return struct {
                const hook_index = index;
                var original: ?*anyopaque = null;
                fn detour(this: *anyopaque, text: ?*anyopaque, method: ?*anyopaque) callconv(.c) void {
                    const invoke: SetterFn = @ptrCast(original.?);
                    // The first text is set on the main thread after the runtime has started.
                    if (jp and LateText.state == .waiting) LateText.install();
                    if (jp) if (on_text) |callback| callback();
                    if (jp) @import("jp_font.zig").onText(this);
                    if (jp) Notice.sync();
                    if (jp) if (Notice.find(text)) |source| Notice.remember(this, hook_index, source);
                    if (comptime Fit.applies(hook_index)) {
                        if (@import("jp_language.zig").isEnglish()) {
                            const set: ?*String = @ptrCast(@alignCast(text));
                            Fit.apply(this, if (set) |string| string.slice().len else 0);
                        }
                    }
                    var shown = Self.translated(this, text);
                    if (comptime jp and Fit.applies(hook_index)) {
                        if (StoryLine.japanese(this, text)) |line| shown = line;
                    }
                    if (comptime Fit.applies(hook_index)) {
                        if (jp) if (Ruled.wrap(this, shown)) |ruled| {
                            shown = ruled;
                        };
                    }
                    if (comptime jp and Fit.applies(hook_index)) {
                        if (CatalogName.apply(this, shown)) |named| shown = named;
                    }
                    if (comptime Fit.applies(hook_index)) TabName.applyTo(this, shown);
                    if (comptime Fit.applies(hook_index)) Larger.apply(this);
                    if (comptime jp and !Fit.applies(hook_index))
                        @import("jp_font.zig").onLegacyText(this, shown, @import("jp_language.zig").isEnglish());
                    if (comptime jp and Fit.applies(hook_index)) StoryLine.remember(this, text, shown);
                    if (comptime jp and Fit.applies(hook_index)) QuestName.notice(this, text);
                    invoke(this, if (comptime jp and Fit.applies(hook_index)) lineBreaks(shown) else shown, method);
                    if (comptime Fit.applies(hook_index)) Objective.apply(this, shown);
                    if (comptime Fit.applies(hook_index)) PanelFit.apply(this, shown);
                    if (comptime Fit.applies(hook_index)) TagPill.apply(this, shown);
                    if (comptime Fit.applies(hook_index)) WidthFit.apply(this, shown);
                }
            };
        }

        fn Enable(comptime index: usize) type {
            return struct {
                var original: ?*anyopaque = null;
                fn detour(this: *anyopaque, method: ?*anyopaque) callconv(.c) void {
                    const invoke: EnableFn = @ptrCast(original.?);
                    invoke(this, method);
                    if (jp and LateText.state == .waiting) LateText.install();
                    if (jp) @import("jp_font.zig").onText(this);
                    const getter: GetterFn = @ptrFromInt(Self.base + enables[index].getter);
                    const text = getter(this, null);
                    if (comptime Fit.applies(enables[index].setter_index)) {
                        if (@import("jp_language.zig").isEnglish()) {
                            const shown: ?*String = @ptrCast(@alignCast(text));
                            Fit.apply(this, if (shown) |string| string.slice().len else 0);
                        }
                    }
                    if (jp) if (Notice.find(text)) |source| Notice.remember(this, enables[index].setter_index, source);
                    var replacement = Self.translated(this, text);
                    if (comptime jp and Fit.applies(enables[index].setter_index)) {
                        if (StoryLine.japanese(this, text)) |line| replacement = line;
                    }
                    if (comptime Fit.applies(enables[index].setter_index)) {
                        if (Ruled.wrap(this, replacement)) |ruled| replacement = ruled;
                    }
                    if (comptime jp and Fit.applies(enables[index].setter_index)) {
                        if (CatalogName.apply(this, replacement)) |named| replacement = named;
                    }
                    if (comptime Fit.applies(enables[index].setter_index)) TabName.applyTo(this, replacement);
                    if (comptime Fit.applies(enables[index].setter_index)) Larger.apply(this);
                    if (comptime jp and !Fit.applies(enables[index].setter_index))
                        @import("jp_font.zig").onLegacyText(this, replacement, @import("jp_language.zig").isEnglish());
                    if (comptime jp and Fit.applies(enables[index].setter_index)) StoryLine.remember(this, text, replacement);
                    if (replacement != text) {
                        const setter: SetterFn = @ptrCast(Setter(enables[index].setter_index).original.?);
                        setter(this, replacement, null);
                    }
                    if (comptime Fit.applies(enables[index].setter_index)) PanelFit.apply(this, replacement);
                    if (comptime Fit.applies(enables[index].setter_index)) TagPill.apply(this, replacement);
                    if (comptime Fit.applies(enables[index].setter_index)) WidthFit.apply(this, replacement);
                }
            };
        }

        const ToggleStatus = struct {
            const rva = 0x491aa50; // LToggle.UpdateStatus
            const component_count_rva = 0xd0df360; // GameObject.GetComponentCount
            const component_at_index_rva = 0xd0df1e0; // GameObject.GetComponentAtIndex
            const ClassNameFn = *const fn (*const anyopaque) callconv(.c) [*:0]const u8;
            var original: ?*anyopaque = null;
            var class_name: ClassNameFn = undefined;
            var class_namespace: ClassNameFn = undefined;

            fn detour(this: *anyopaque, method: ?*anyopaque) callconv(.c) void {
                const invoke: EnableFn = @ptrCast(original.?);
                invoke(this, method);
                if (!@import("jp_language.zig").isEnglish()) return;
                if (!isSettingsToggleOff(this, false)) return;

                const component_count: *const fn (*anyopaque, ?*anyopaque) callconv(.c) i32 =
                    @ptrFromInt(base + component_count_rva);
                const component_at_index: *const fn (*anyopaque, i32, ?*anyopaque) callconv(.c) ?*anyopaque =
                    @ptrFromInt(base + component_at_index_rva);
                const offset = @intFromPtr(this);
                // The prefab uses separate GameObjects for the selected and unselected captions.
                for ([_]usize{ 0x1a8, 0x1b0 }) |field| {
                    const target: *const ?*anyopaque = @ptrFromInt(offset + field);
                    const graphic = target.* orelse continue;
                    // Its captions have RectTransform, CanvasRenderer, then LTextMeshProUGUI.
                    if (component_count(graphic, null) <= 2) continue;
                    const caption = component_at_index(graphic, 2, null) orelse continue;
                    const klass: *const ?*const anyopaque = @ptrCast(@alignCast(caption));
                    const type_info = klass.* orelse continue;
                    if (!std.mem.eql(u8, std.mem.span(class_name(type_info)), "LTextMeshProUGUI") or
                        !std.mem.eql(u8, std.mem.span(class_namespace(type_info)), "Lens.Framework.UI")) continue;
                    const getter: GetterFn = @ptrFromInt(base + enables[1].getter);
                    const text = getter(caption, null) orelse continue;
                    const source: *String = @ptrCast(@alignCast(text));
                    if (!english.isCloseLabel(source.slice())) continue;
                    const setter: SetterFn = @ptrCast(Setter(1).original.?);
                    setter(caption, @ptrCast(String.fromUtf16(english.closeLabel(true))), null);
                }
            }

            fn init() error{NativeTextHookFailed}!void {
                const target: [*]const u8 = @ptrFromInt(base + rva);
                const component_count: [*]const u8 = @ptrFromInt(base + component_count_rva);
                const component_at_index: [*]const u8 = @ptrFromInt(base + component_at_index_rva);
                if (!std.mem.eql(u8, target[0..32], &.{
                    0x40, 0x53, 0x48, 0x83, 0xec, 0x20, 0x80, 0x3d, 0xec, 0x09, 0xee, 0x0c, 0x00, 0x48, 0x8b, 0xd9,
                    0x75, 0x1f, 0x48, 0x8d, 0x0d, 0x27, 0x9c, 0x71, 0x0c, 0xe8, 0xd2, 0x8f, 0x89, 0xfc, 0x48, 0x8d,
                }) or !std.mem.eql(u8, component_count[0..32], &.{
                    0x40, 0x53, 0x48, 0x83, 0xec, 0x20, 0x48, 0x8b, 0x05, 0x4b, 0x6b, 0x76, 0x04, 0x48, 0x8b, 0xd9,
                    0x48, 0x85, 0xc0, 0x75, 0x13, 0x48, 0x8d, 0x0d, 0x7c, 0x93, 0x9e, 0x00, 0xe8, 0xaf, 0x49, 0x0d,
                }) or !std.mem.eql(u8, component_at_index[0..32], &.{
                    0x48, 0x89, 0x5c, 0x24, 0x08, 0x57, 0x48, 0x83, 0xec, 0x20, 0x8b, 0xda, 0x48, 0x8b, 0xf9, 0x85,
                    0xd2, 0x78, 0x59, 0x48, 0x8b, 0x05, 0xbe, 0x6c, 0x76, 0x04, 0x48, 0x85, 0xc0, 0x75, 0x13, 0x48,
                })) return error.NativeTextHookFailed;
                const module: *winapi.HMODULE = @ptrFromInt(base);
                class_name = @ptrCast(winapi.GetProcAddress(module, "il2cpp_class_get_name") orelse return error.NativeTextHookFailed);
                class_namespace = @ptrCast(winapi.GetProcAddress(module, "il2cpp_class_get_namespace") orelse return error.NativeTextHookFailed);
                if (MH_CreateHook(@ptrFromInt(base + rva), &detour, &original) != 0)
                    return error.NativeTextHookFailed;
            }
        };

        /// Text can reach a label without passing the setters above: TMP_Text.SetText, or a
        /// subclass that stores it itself. TextMeshProUGUI.Rebuild runs before a changed label
        /// is drawn, so translating there covers every route. The method is found by name
        /// once the runtime is up; if anything is not as expected the hook is left out.
        /// What it catches is listed in english-late-text.utf16le, with the label's class.
        const LateText = struct {
            const RebuildFn = *const fn (*anyopaque, i32, ?*anyopaque) callconv(.c) void;
            const Ptr = *anyopaque;
            var domain_get: *const fn () callconv(.c) ?Ptr = undefined;
            var domain_get_assemblies: *const fn (Ptr, *usize) callconv(.c) ?[*]const Ptr = undefined;
            var assembly_get_image: *const fn (Ptr) callconv(.c) ?Ptr = undefined;
            var class_from_name: *const fn (Ptr, [*:0]const u8, [*:0]const u8) callconv(.c) ?Ptr = undefined;
            var class_get_method_from_name: *const fn (Ptr, [*:0]const u8, i32) callconv(.c) ?Ptr = undefined;

            var state: enum { off, waiting, installed, failed } = .off;
            var original: ?*anyopaque = null;
            var getter: GetterFn = undefined;
            var setter_original: *const ?*anyopaque = undefined;
            var seen: [256]u64 = @splat(0);
            var seen_count: usize = 0;

            fn note(text: []const u16, label: ?*anyopaque) void {
                const target = late_text_file orelse return;
                const file = _wfopen(target, std.unicode.utf8ToUtf16LeStringLiteral("ab")) orelse return;
                defer _ = fclose(file);
                if (label) |object| {
                    const klass: *const ?*const anyopaque = @ptrCast(@alignCast(object));
                    if (klass.*) |type_info| for (std.mem.span(ToggleStatus.class_name(type_info))) |byte| {
                        _ = fwrite(&.{ byte, 0 }, 1, 2, file);
                    };
                    _ = fwrite(&.{ 9, 0 }, 1, 2, file);
                }
                const bytes = std.mem.sliceAsBytes(text);
                _ = fwrite(bytes.ptr, 1, bytes.len, file);
                _ = fwrite(&.{ 10, 0 }, 1, 2, file);
            }

            fn detour(this: *anyopaque, update: i32, method: ?*anyopaque) callconv(.c) void {
                const text = getter(this, null);
                const replacement = Self.translated(this, text);
                if (jp) StoryLine.remember(this, text, replacement);
                if (replacement != text) {
                    const source = @as(*String, @ptrCast(@alignCast(text.?))).slice();
                    const hash = std.hash.Fnv1a_64.hash(std.mem.sliceAsBytes(source));
                    if (seen_count < seen.len and std.mem.indexOfScalar(u64, seen[0..seen_count], hash) == null) {
                        seen[seen_count] = hash;
                        seen_count += 1;
                        note(source, this);
                    }
                    const setter: SetterFn = @ptrCast(setter_original.*.?);
                    setter(this, replacement, null);
                }
                const invoke: RebuildFn = @ptrCast(original.?);
                invoke(this, update, method);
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

            /// The compiled code of a method; the first field of the runtime's method record.
            fn code(class: Ptr, name: [*:0]const u8, param_count: i32) ?usize {
                const method = class_get_method_from_name(class, name, param_count) orelse return null;
                return @as(*const usize, @ptrCast(@alignCast(method))).*;
            }

            fn install() void {
                @setEvalBranchQuota(20_000); // the messages below are converted at compile time
                defer if (state != .installed) @import("hook_status.zig").warn("LateTextHookFailed");
                const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
                state = .failed;
                const text_class = findClass("TMPro", "TMP_Text") orelse return note(utf16("TMP_Text was not found"), null);
                const label_class = findClass("TMPro", "TextMeshProUGUI") orelse return note(utf16("TextMeshProUGUI was not found"), null);
                const set_text = code(text_class, "set_text", 1) orelse return note(utf16("TMP_Text.set_text was not found"), null);
                const rebuild = code(label_class, "Rebuild", 1) orelse return note(utf16("TextMeshProUGUI.Rebuild was not found"), null);
                // Use the getter and setter already hooked for this class, whichever entry it is.
                inline for (enables) |entry| {
                    if (set_text == base + setter_rvas[entry.setter_index]) {
                        getter = @ptrFromInt(base + entry.getter);
                        setter_original = &Setter(entry.setter_index).original;
                        const target: *anyopaque = @ptrFromInt(rebuild);
                        if (MH_CreateHook(target, &detour, &original) != 0 or MH_EnableHook(target) != 0)
                            return note(utf16("TextMeshProUGUI.Rebuild could not be hooked"), null);
                        state = .installed;
                        return note(utf16("TextMeshProUGUI.Rebuild is hooked"), null);
                    }
                }
                note(utf16("TMP_Text.set_text is not one of the hooked setters"), null);
            }

            fn init() void {
                const module: *winapi.HMODULE = @ptrFromInt(base);
                inline for (.{
                    .{ &domain_get, "il2cpp_domain_get" },
                    .{ &domain_get_assemblies, "il2cpp_domain_get_assemblies" },
                    .{ &assembly_get_image, "il2cpp_assembly_get_image" },
                    .{ &class_from_name, "il2cpp_class_from_name" },
                    .{ &class_get_method_from_name, "il2cpp_class_get_method_from_name" },
                }) |entry| entry[0].* = @ptrCast(winapi.GetProcAddress(module, entry[1]) orelse {
                    @import("hook_status.zig").warn("LateTextHookFailed");
                    return;
                });
                state = .waiting;
            }
        };

        /// The options a character or object offers when you interact with it ("Talk",
        /// "Suggest going to ...") are shortened by the game before they reach a label: it
        /// keeps 15 characters of a short option and 30 of a long one, ends it with "...", and
        /// breaks a long one after 15. Those counts suit Japanese. English with the same
        /// meaning has more letters and lost its end ("Suggest going to Bond-Tying Ar..."),
        /// although the labels have room: they wrap, and they shrink text that is too wide.
        ///
        /// The shortening is CellInteractItem.ClampInteractText, compiled into
        /// CellInteractItem.RefreshUI, which sets the option's text; nothing calls the function
        /// itself. So after RefreshUI runs, while English is shown, a text it may have
        /// shortened (more than 15 characters) is set again whole, on the same two text
        /// binders it uses. If the method is not the expected one the hook is left out.
        const InteractClamp = struct {
            const refresh_rva = 0x2917970; // CellInteractItem.RefreshUI
            // (this, bShort, type, index, totalCount, InteractItemData data, bSel, method)
            const RefreshFn = *const fn (*anyopaque, u8, i32, i32, i32, ?*anyopaque, u8, ?*anyopaque) callconv(.c) void;
            const data_text_offset = 0x18; // InteractItemData: the option's text
            const binder_offsets = [_]usize{ 0x108, 0x130 }; // CellInteractItem: the text binders
            const shortest_clamped = 15;
            const set_value_rva = 0x9319010; // LTextMeshProUGUIBinderWrap<string>.set_Value
            const set_value_method_rva = 0x1108fa88; // its method record, filled in on first use
            var refresh_original: ?*anyopaque = null;

            fn refreshDetour(this: *anyopaque, short: u8, kind: i32, index: i32, total: i32, data: ?*anyopaque, selected: u8, method: ?*anyopaque) callconv(.c) void {
                const invoke: RefreshFn = @ptrCast(refresh_original.?);
                invoke(this, short, kind, index, total, data, selected, method);
                if (!@import("jp_language.zig").isEnglish()) return;
                const item = data orelse return;
                const text = @as(*const ?*anyopaque, @ptrFromInt(@intFromPtr(item) + data_text_offset)).* orelse return;
                const string: *String = @ptrCast(@alignCast(text));
                if (string.slice().len <= shortest_clamped) return;
                const record = @as(*const ?*anyopaque, @ptrFromInt(base + set_value_method_rva)).* orelse return;
                const set_value: *const fn (*anyopaque, ?*anyopaque, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + set_value_rva);
                for (binder_offsets) |offset| set_value(@ptrFromInt(@intFromPtr(this) + offset), text, record);
            }

            fn init() void {
                const refresh: [*]const u8 = @ptrFromInt(base + refresh_rva);
                // The prologue, and the stores of the text onto the two binders.
                const setting = refresh + (0x2917bf3 - refresh_rva);
                if (!std.mem.eql(u8, refresh[0..32], &.{
                    0x48, 0x89, 0x5c, 0x24, 0x08, 0x48, 0x89, 0x74, 0x24, 0x10, 0x48, 0x89, 0x7c, 0x24, 0x18, 0x55,
                    0x41, 0x56, 0x41, 0x57, 0x48, 0x8b, 0xec, 0x48, 0x83, 0xec, 0x60, 0x80, 0x3d, 0x9b, 0x5f, 0xec,
                }) or !std.mem.eql(u8, setting[0..40], &.{
                    0x4c, 0x8b, 0x05, 0x8e, 0x7e, 0x77, 0x0e, 0x48, 0x8d, 0x8f, 0x08, 0x01, 0x00, 0x00, 0x48, 0x8b,
                    0xd6, 0xe8, 0x07, 0x14, 0xa0, 0x06, 0x4c, 0x8b, 0x05, 0x78, 0x7e, 0x77, 0x0e, 0x48, 0x8d, 0x8f,
                    0x30, 0x01, 0x00, 0x00, 0x48, 0x8b, 0xd6, 0xe8,
                }) or MH_CreateHook(@ptrFromInt(base + refresh_rva), &refreshDetour, &refresh_original) != 0)
                    @import("hook_status.zig").warn("InteractTextHookFailed");
            }
        };

        /// The quest tracker shortens a name of more than 10 characters to its first 9 and
        /// "...", and from time to time slides the whole name past. That suits Japanese; an
        /// English name is cut after a word or two ("Trail of ..."), and as nearly every
        /// English name has more than 10 characters, nearly every one would slide.
        ///
        /// CellTaskItem.RefreshTimers sets the name, and for a long one sets it shortened and
        /// starts the timer that slides it. While English is shown the whole name is set again
        /// after it, and if the name fits its row the slide is stopped (CellTaskItem.Reset, which
        /// RefreshTimers itself calls first); a name too long for the row still slides. The
        /// label is the one the setters see the name set on during RefreshTimers.
        /// CellNewTaskItem.TruncateText shortens the name of a quest that has just been added,
        /// and is passed the name through whole. The tracker also carries a copy of the
        /// shortening compiled into the callback that ends a slide, so after that callback the
        /// whole name is set again. A function that is not the expected one is left unhooked.
        const QuestName = struct {
            const refresh_timers_rva = 0x34313a0; // CellTaskItem.RefreshTimers: (this)
            const reset_rva = 0x3431830; // CellTaskItem.Reset: (this)
            const added_rva = 0x33e8c10; // instance: (this, text)
            const slide_end_rva = 0x34342f0; // CellTaskItem.<RefreshTimers>b__135_1: (this)
            /// More characters than this and the tracker shortens and slides a name.
            const longest_unshortened = 10;
            const Rect = extern struct { x: f32, y: f32, width: f32, height: f32 };
            // CellTaskItem fields the callback itself uses: the name's text binder and the name.
            const binder_offset = 0x80;
            const name_offset = 0x248;
            const set_value_rva = 0x9319010; // LTextMeshProUGUIBinderWrap<string>.set_Value
            const set_value_method_rva = 0x1108fa88; // its method record, filled in on first use
            const SlideEndFn = *const fn (*anyopaque, ?*anyopaque) callconv(.c) void;
            var slide_end_original: ?*anyopaque = null;

            fn slideEndDetour(this: *anyopaque, method: ?*anyopaque) callconv(.c) void {
                const invoke: SlideEndFn = @ptrCast(slide_end_original.?);
                invoke(this, method);
                if (!@import("jp_language.zig").isEnglish()) return;
                const address = @intFromPtr(this);
                const name = @as(*const ?*anyopaque, @ptrFromInt(address + name_offset)).* orelse return;
                const record = @as(*const ?*anyopaque, @ptrFromInt(base + set_value_method_rva)).* orelse return;
                const set_value: *const fn (*anyopaque, ?*anyopaque, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + set_value_rva);
                set_value(@ptrFromInt(address + binder_offset), name, record);
            }

            var refresh_timers_original: ?*anyopaque = null;
            /// The name RefreshTimers is setting, and the label the setters saw it set on.
            var awaited: ?*anyopaque = null;
            var name_label: ?*anyopaque = null;

            /// Called by the setters with each text set and its label.
            fn notice(label: *anyopaque, text: ?*anyopaque) void {
                if (awaited != null and text == awaited) name_label = label;
            }

            fn refreshTimersDetour(this: *anyopaque, method: ?*anyopaque) callconv(.c) void {
                const invoke: SlideEndFn = @ptrCast(refresh_timers_original.?);
                const address = @intFromPtr(this);
                const name = @as(*const ?*anyopaque, @ptrFromInt(address + name_offset)).*;
                awaited = name;
                name_label = null;
                invoke(this, method);
                awaited = null;
                if (!@import("jp_language.zig").isEnglish()) return;
                const string: *String = @ptrCast(@alignCast(name orelse return));
                if (string.slice().len <= longest_unshortened) return; // neither shortened nor slid
                const record = @as(*const ?*anyopaque, @ptrFromInt(base + set_value_method_rva)).* orelse return;
                const set_value: *const fn (*anyopaque, ?*anyopaque, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + set_value_rva);
                set_value(@ptrFromInt(address + binder_offset), name, record);
                const label = name_label orelse return;
                name_label = null;
                const get_transform: GetterFn = @ptrFromInt(base + 0xd0dcb60);
                const get_parent: GetterFn = @ptrFromInt(base + 0xd10a590);
                const get_rect: *const fn (*anyopaque, *Rect, ?*anyopaque) callconv(.c) void = @ptrFromInt(base + 0xd0fe200); // RectTransform.get_rect_Injected
                const preferred: *const fn (*anyopaque, ?*anyopaque) callconv(.c) f32 = @ptrFromInt(base + 0xcfe52b0); // TMP_Text.get_preferredWidth
                const mask = get_parent(get_transform(label, null) orelse return, null) orelse return;
                const row = get_parent(mask, null) orelse return;
                var room: Rect = undefined;
                get_rect(row, &room, null);
                if (!(room.width > 1) or preferred(label, null) > room.width) return;
                const reset: SlideEndFn = @ptrFromInt(base + reset_rva);
                reset(this, null); // stops the slide's timer and tween
            }

            const AddedFn = *const fn (?*anyopaque, ?*anyopaque, ?*anyopaque) callconv(.c) ?*anyopaque;
            var added_original: ?*anyopaque = null;

            fn addedDetour(this: ?*anyopaque, text: ?*anyopaque, method: ?*anyopaque) callconv(.c) ?*anyopaque {
                if (text != null and @import("jp_language.zig").isEnglish()) return text;
                const invoke: AddedFn = @ptrCast(added_original.?);
                return invoke(this, text, method);
            }

            fn init() void {
                const refresh_timers: [*]const u8 = @ptrFromInt(base + refresh_timers_rva);
                const reset: [*]const u8 = @ptrFromInt(base + reset_rva);
                const added: [*]const u8 = @ptrFromInt(base + added_rva);
                if (!std.mem.eql(u8, refresh_timers[0..32], &.{
                    0x40, 0x53, 0x48, 0x83, 0xec, 0x40, 0x80, 0x3d, 0x95, 0x37, 0x3b, 0x0e, 0x00, 0x48, 0x8b, 0xd9,
                    0x75, 0x5b, 0x48, 0x8d, 0x0d, 0x6f, 0x40, 0xf4, 0x0d, 0xe8, 0x82, 0x26, 0xd8, 0xfd, 0x48, 0x8d,
                }) or !std.mem.eql(u8, reset[0..32], &.{
                    0x40, 0x53, 0x48, 0x83, 0xec, 0x20, 0x80, 0x3d, 0x17, 0x33, 0x3b, 0x0e, 0x00, 0x48, 0x8b, 0xd9,
                    0x75, 0x13, 0x48, 0x8d, 0x0d, 0xdf, 0x52, 0xf4, 0x0d, 0xe8, 0xf2, 0x21, 0xd8, 0xfd, 0xc6, 0x05,
                }) or MH_CreateHook(@ptrFromInt(base + refresh_timers_rva), &refreshTimersDetour, &refresh_timers_original) != 0)
                    @import("hook_status.zig").warn("QuestNameHookFailed");
                if (!std.mem.eql(u8, added[0..32], &.{
                    0x48, 0x89, 0x5c, 0x24, 0x08, 0x57, 0x48, 0x83, 0xec, 0x20, 0x80, 0x3d, 0x9d, 0xbc, 0x3f, 0x0e,
                    0x00, 0x48, 0x8b, 0xda, 0x48, 0x8b, 0xf9, 0x75, 0x2b, 0x48, 0x8d, 0x0d, 0x20, 0x93, 0xf1, 0x0d,
                }) or MH_CreateHook(@ptrFromInt(base + added_rva), &addedDetour, &added_original) != 0)
                    @import("hook_status.zig").warn("QuestNameHookFailed");
                const slide_end: [*]const u8 = @ptrFromInt(base + slide_end_rva);
                const set_value: [*]const u8 = @ptrFromInt(base + set_value_rva);
                if (!std.mem.eql(u8, slide_end[0..32], &.{
                    0x40, 0x53, 0x48, 0x83, 0xec, 0x30, 0x80, 0x3d, 0x8d, 0x08, 0x3b, 0x0e, 0x00, 0x48, 0x8b, 0xd9,
                    0x75, 0x2b, 0x48, 0x8d, 0x0d, 0x67, 0x9e, 0xf1, 0x0d, 0xe8, 0x32, 0xf7, 0xd7, 0xfd, 0x48, 0x8d,
                }) or !std.mem.eql(u8, set_value[0..16], &.{
                    0x48, 0x89, 0x5c, 0x24, 0x08, 0x48, 0x89, 0x74, 0x24, 0x10, 0x57, 0x48, 0x83, 0xec, 0x30, 0x80,
                }) or MH_CreateHook(@ptrFromInt(base + slide_end_rva), &slideEndDetour, &slide_end_original) != 0)
                    @import("hook_status.zig").warn("QuestNameHookFailed");
            }
        };

        pub fn init(module_base: usize) error{NativeTextHookFailed}!void {
            base = module_base;
            if (MH_Initialize() != 0) return error.NativeTextHookFailed;
            inline for (setter_rvas, 0..) |rva, i| {
                if (MH_CreateHook(@ptrFromInt(base + rva), &Setter(i).detour, &Setter(i).original) != 0)
                    return error.NativeTextHookFailed;
            }
            inline for (enables, 0..) |entry, i| {
                if (MH_CreateHook(@ptrFromInt(base + entry.rva), &Enable(i).detour, &Enable(i).original) != 0)
                    return error.NativeTextHookFailed;
            }
            if (jp) {
                try ToggleStatus.init();
                LateText.init();
                InteractClamp.init();
                QuestName.init();
                PreferredWidth.init();
                Notice.init(@ptrFromInt(base));
            }
            if (MH_EnableHook(null) != 0) return error.NativeTextHookFailed;
        }
    };
}
