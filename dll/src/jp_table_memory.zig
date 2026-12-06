//! Table text the patch gave English, remembered so that English already on screen can be
//! traced back to its Japanese after a switch to Japanese.
//!
//! Story lines are translated as the game reads them from its tables, before it fills in
//! names and picks one of a line's gendered forms ("...|..."); the game then keeps the
//! English itself and does not read the line again. Each table entry given English is
//! remembered (its group and key, and enough of its English to rule it out quickly), and
//! `japaneseFor` finds the entry whose English matches a text and makes the same text from
//! its Japanese: the same form, with the same values in its "{name}" slots.
const std = @import("std");

const longest_group = 48;
const prefix_length = 16;
const most_forms = 4;

const Entry = struct {
    used: bool = false,
    key: i64 = 0,
    group_length: u8 = 0,
    group: [longest_group]u16 = undefined,
    /// The English as the table hook returned it.
    english: u64 = 0,
    /// Whether the English has forms or slots, so a shown text can differ from it.
    shaped: bool = false,
    /// The text before the first slot of each form, up to `prefix_length` units.
    forms: u8 = 0,
    prefix_lengths: [most_forms]u8 = @splat(0),
    prefixes: [most_forms][prefix_length]u16 = undefined,
};

var entries: [512]Entry = @splat(.{});
var next_entry: usize = 0;

fn hashOf(text: []align(1) const u16) u64 {
    var hasher = std.hash.Fnv1a_64.init();
    for (text) |unit| hasher.update(std.mem.asBytes(&unit));
    return hasher.final();
}

/// Called by the table hook with the English it returns for `group` and `key`.
pub fn remember(group: []const u16, key: i64, made: []align(1) const u16) void {
    var copy: [1024]u16 = undefined;
    if (group.len > longest_group or made.len == 0 or made.len > copy.len) return;
    for (made, 0..) |unit, i| copy[i] = unit;
    const english: []const u16 = copy[0..made.len];
    const hash = hashOf(english);
    for (&entries) |*entry| {
        if (entry.used and entry.key == key and entry.english == hash and
            std.mem.eql(u16, entry.group[0..entry.group_length], group)) return;
    }
    const entry = &entries[next_entry];
    next_entry = (next_entry + 1) % entries.len;
    entry.* = .{ .used = true, .key = key, .group_length = @intCast(group.len), .english = hash };
    @memcpy(entry.group[0..group.len], group);
    entry.shaped = std.mem.indexOfAny(u16, english, &.{ '|', '{' }) != null;
    if (!entry.shaped) return;
    var forms = std.mem.splitScalar(u16, english, '|');
    while (forms.next()) |form| {
        if (entry.forms == most_forms) {
            entry.forms = 0; // too many to check quickly: always a candidate
            break;
        }
        const before_slot = std.mem.indexOfScalar(u16, form, '{') orelse form.len;
        const length = @min(before_slot, prefix_length);
        @memcpy(entry.prefixes[entry.forms][0..length], form[0..length]);
        entry.prefix_lengths[entry.forms] = @intCast(length);
        entry.forms += 1;
    }
}

fn mayMatch(entry: *const Entry, shown: []const u16) bool {
    if (entry.forms == 0) return true;
    for (0..entry.forms) |i| {
        const prefix = entry.prefixes[i][0..entry.prefix_lengths[i]];
        if (std.mem.startsWith(u16, shown, prefix)) return true;
    }
    return false;
}

/// Reads an entry's table text again: its Japanese into `japanese` and the English the
/// patch makes of it into `english`, returning both, or null.
pub const Texts = struct { japanese: []const u16, english: []const u16 };
pub const Fetch = *const fn (group: []const u16, key: i64, japanese: []u16, english: []u16) ?Texts;

/// The Japanese for `shown`, an English text made from a remembered entry, written to
/// `buffer`; null if no entry matches.
pub fn japaneseFor(shown: []const u16, buffer: []u16, fetch: Fetch) ?[]const u16 {
    if (shown.len == 0) return null;
    const hash = hashOf(shown);
    var japanese: [1024]u16 = undefined;
    var english: [1024]u16 = undefined;
    var i: usize = 0;
    while (i < entries.len) : (i += 1) {
        // Newest first.
        const entry = &entries[(next_entry + entries.len - 1 - i) % entries.len];
        if (!entry.used) continue;
        const exact = entry.english == hash;
        if (!exact and !(entry.shaped and mayMatch(entry, shown))) continue;
        const texts = fetch(entry.group[0..entry.group_length], entry.key, &japanese, &english) orelse continue;
        if (exact and std.mem.eql(u16, texts.english, shown)) {
            if (texts.japanese.len > buffer.len) return null;
            @memcpy(buffer[0..texts.japanese.len], texts.japanese);
            return buffer[0..texts.japanese.len];
        }
        if (restore(shown, texts.english, texts.japanese, buffer)) |line| return line;
    }
    return null;
}

const most_slots = 8;
const Slot = struct { name: []const u16, value: []const u16 };
const Slots = struct { items: [most_slots]Slot = undefined, count: usize = 0 };

/// The slot ("{name}") starting at or after `from` in `text`: its start and end.
fn nextSlot(text: []const u16, from: usize) ?struct { start: usize, end: usize } {
    var i = from;
    while (i < text.len) : (i += 1) {
        if (text[i] != '{') continue;
        var end = i + 1;
        while (end < text.len and switch (text[end]) {
            'A'...'Z', 'a'...'z', '0'...'9', '_' => true,
            else => false,
        }) end += 1;
        if (end > i + 1 and end < text.len and text[end] == '}') return .{ .start = i, .end = end + 1 };
    }
    return null;
}

/// The values `shown` has in the slots of `form`, if it is `form` with its slots filled.
fn match(shown: []const u16, form: []const u16) ?Slots {
    var slots: Slots = .{};
    var at_form: usize = 0;
    var at_shown: usize = 0;
    while (true) {
        const slot = nextSlot(form, at_form);
        const literal = form[at_form..if (slot) |s| s.start else form.len];
        if (!std.mem.startsWith(u16, shown[at_shown..], literal)) return null;
        at_shown += literal.len;
        const found = slot orelse return if (at_shown == shown.len) slots else null;
        at_form = found.end;
        const following = nextSlot(form, at_form);
        const after = form[at_form..if (following) |s| s.start else form.len];
        const value_end = if (after.len == 0) blk: {
            if (following != null) return null; // two slots side by side cannot be told apart
            break :blk shown.len;
        } else if (following == null) blk: {
            if (!std.mem.endsWith(u16, shown, after) or shown.len - after.len < at_shown) return null;
            break :blk shown.len - after.len;
        } else at_shown + (std.mem.indexOf(u16, shown[at_shown..], after) orelse return null);
        if (slots.count == most_slots) return null;
        slots.items[slots.count] = .{ .name = form[found.start + 1 .. found.end - 1], .value = shown[at_shown..value_end] };
        slots.count += 1;
        at_shown = value_end;
    }
}

/// `form` with its slots filled from `slots`; a slot without a value is left as it is.
fn fill(form: []const u16, slots: Slots, buffer: []u16) ?[]const u16 {
    var length: usize = 0;
    var at: usize = 0;
    while (true) {
        const slot = nextSlot(form, at);
        const literal = form[at..if (slot) |s| s.start else form.len];
        if (buffer.len - length < literal.len) return null;
        @memcpy(buffer[length..][0..literal.len], literal);
        length += literal.len;
        const found = slot orelse return buffer[0..length];
        const name = form[found.start + 1 .. found.end - 1];
        var piece = form[found.start..found.end];
        for (slots.items[0..slots.count]) |item| {
            if (std.mem.eql(u16, item.name, name)) piece = item.value;
        }
        if (buffer.len - length < piece.len) return null;
        @memcpy(buffer[length..][0..piece.len], piece);
        length += piece.len;
        at = found.end;
    }
}

/// The Japanese form, filled, for `shown` made from one of `english`'s forms.
fn restore(shown: []const u16, english: []const u16, japanese: []const u16, buffer: []u16) ?[]const u16 {
    const english_forms = std.mem.count(u16, english, &.{'|'}) + 1;
    const japanese_forms = std.mem.count(u16, japanese, &.{'|'}) + 1;
    if (english_forms != japanese_forms) {
        const slots = match(shown, english) orelse return null;
        return fill(japanese, slots, buffer);
    }
    var english_parts = std.mem.splitScalar(u16, english, '|');
    var japanese_parts = std.mem.splitScalar(u16, japanese, '|');
    while (english_parts.next()) |form| {
        const japanese_form = japanese_parts.next().?;
        const slots = match(shown, form) orelse continue;
        return fill(japanese_form, slots, buffer);
    }
    return null;
}

const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;

test "a gendered form is traced back to the same Japanese form" {
    var buffer: [64]u16 = undefined;
    const english = utf16("What are you looking at, man?|What are you looking at?");
    const japanese = utf16("なにを見てるんだ？|なにを見てるの？");
    try std.testing.expectEqualSlices(u16, utf16("なにを見てるの？"), restore(utf16("What are you looking at?"), english, japanese, &buffer).?);
    try std.testing.expectEqualSlices(u16, utf16("なにを見てるんだ？"), restore(utf16("What are you looking at, man?"), english, japanese, &buffer).?);
    try std.testing.expect(restore(utf16("Something else"), english, japanese, &buffer) == null);
}

test "slot values are carried into the Japanese" {
    var buffer: [64]u16 = undefined;
    const english = utf16("Welcome back, {playerName}. Ready?");
    const japanese = utf16("おかえり、{playerName}。準備はいい？");
    try std.testing.expectEqualSlices(u16, utf16("おかえり、kowa。準備はいい？"), restore(utf16("Welcome back, kowa. Ready?"), english, japanese, &buffer).?);
    const ending = utf16("Thanks, {playerName}");
    try std.testing.expectEqualSlices(u16, utf16("ありがとう、kowa"), restore(utf16("Thanks, kowa"), ending, utf16("ありがとう、{playerName}"), &buffer).?);
    try std.testing.expect(restore(utf16("Hello kowa"), english, japanese, &buffer) == null);
}

test "remembered entries are found from the English shown" {
    const Table = struct {
        fn fetch(group: []const u16, key: i64, japanese: []u16, english: []u16) ?Texts {
            _ = group;
            const pair: [2][]const u16 = switch (key) {
                1 => .{ utf16("こんにちは"), utf16("Hello") },
                2 => .{ utf16("{playerName}、またね|{playerName}、またねー"), utf16("See you, {playerName}|See ya, {playerName}") },
                else => return null,
            };
            @memcpy(japanese[0..pair[0].len], pair[0]);
            @memcpy(english[0..pair[1].len], pair[1]);
            return .{ .japanese = japanese[0..pair[0].len], .english = english[0..pair[1].len] };
        }
    };
    remember(utf16("story"), 1, utf16("Hello"));
    remember(utf16("story"), 2, utf16("See you, {playerName}|See ya, {playerName}"));
    var buffer: [64]u16 = undefined;
    try std.testing.expectEqualSlices(u16, utf16("こんにちは"), japaneseFor(utf16("Hello"), &buffer, &Table.fetch).?);
    try std.testing.expectEqualSlices(u16, utf16("kowa、またねー"), japaneseFor(utf16("See ya, kowa"), &buffer, &Table.fetch).?);
    try std.testing.expect(japaneseFor(utf16("Goodbye"), &buffer, &Table.fetch) == null);
}
