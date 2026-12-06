//! The translations: exact source-text replacements; unresolved strings keep the original.
//!
//! The launcher writes them from its translation database beside the DLL before the game
//! starts (catalog_files.zig loads them): the game's text (`use`), the account and payment
//! screens it shows natively, and lines translated while the game runs (`useLive`, swapped
//! in whenever the launcher adds some). A catalog is "AZEN0001", a u32 count, then `count`
//! entries of 24 bytes sorted by hash (u64 FNV-1a of the source's UTF-16LE bytes, then the
//! source's offset and length and the English's offset and length, u32 each, in bytes from
//! the catalog's start), then the texts as UTF-16LE.
//!
//! Based on Azur EN Patch by kowa-lski (GNU AGPLv3); its catalogs were built into the DLL.
const std = @import("std");
const header_size = 12;
const entry_size = 24;
const empty: []const u8 = "AZEN0001" ++ [_]u8{0} ** 4;

var data: []const u8 = empty;
var native_data: []const u8 = empty;
/// The live catalog, replaced as a whole from another thread; lookups on the game's thread
/// read whichever one is current. Replaced catalogs stay allocated (they are small).
var live: std.atomic.Value(?*const []const u8) = .init(null);

pub const CatalogError = error{BadCatalog};

fn number(comptime T: type, catalog: []const u8, offset: usize) T {
    return std.mem.readInt(T, catalog[offset..][0..@sizeOf(T)], .little);
}

fn hash(bytes: []const u8) u64 {
    var value: u64 = 14695981039346656037;
    for (bytes) |byte| value = (value ^ byte) *% 1099511628211;
    return value;
}

/// Checks a catalog completely: its header, that every text lies inside it, and that the
/// entries are sorted (`find` searches them in halves).
pub fn check(catalog: []const u8) CatalogError!void {
    if (catalog.len < header_size or !std.mem.eql(u8, catalog[0..8], "AZEN0001")) return error.BadCatalog;
    const count = number(u32, catalog, 8);
    if (count > (catalog.len - header_size) / entry_size) return error.BadCatalog;
    var previous: u64 = 0;
    for (0..count) |i| {
        const entry = header_size + i * entry_size;
        const key = number(u64, catalog, entry);
        if (key < previous) return error.BadCatalog;
        previous = key;
        inline for (.{ 8, 16 }) |at| {
            const offset = number(u32, catalog, entry + at);
            const length = number(u32, catalog, entry + at + 4);
            if (length % 2 != 0 or offset > catalog.len or length > catalog.len - offset) return error.BadCatalog;
        }
    }
}

/// The catalogs of the game's text and of its native screens, checked. They must stay
/// allocated for as long as the patch runs.
pub fn use(main: []const u8, native: []const u8) CatalogError!void {
    try check(main);
    try check(native);
    data = main;
    native_data = native;
}

/// Replaces the live catalog (from any thread). `holder` must stay allocated.
pub fn useLive(holder: *const []const u8) CatalogError!void {
    try check(holder.*);
    live.store(holder, .release);
}

/// How many entries the game's catalog has (0 until `use`).
pub fn entries() u32 {
    return number(u32, data, 8);
}

pub fn lookup(source: []const u16) ?[]align(1) const u16 {
    if (find(data, source)) |found| return found;
    const current = live.load(.acquire) orelse return null;
    return find(current.*, source);
}

pub fn lookupNative(source: []const u16) ?[]align(1) const u16 {
    return find(native_data, source) orelse lookup(source);
}

pub fn isCloseLabel(source: []const u16) bool {
    return std.mem.eql(u16, source, std.unicode.utf8ToUtf16LeStringLiteral("关闭")) or
        std.mem.eql(u16, source, std.unicode.utf8ToUtf16LeStringLiteral("閉じる")) or
        std.mem.eql(u16, source, closeLabel(false));
}

pub fn closeLabel(is_off_caption: bool) []const u16 {
    return if (is_off_caption)
        std.unicode.utf8ToUtf16LeStringLiteral("Off")
    else
        std.unicode.utf8ToUtf16LeStringLiteral("Close");
}

pub fn lookupTable(group: []const u16, source: []const u16) ?[]align(1) const u16 {
    if (std.mem.eql(u16, group, std.unicode.utf8ToUtf16LeStringLiteral("optionData")) and
        isCloseLabel(source))
        return closeLabel(true);
    // A Kibo farm station's requirement joins size names and this word ("小型/中型体型"),
    // which needs a space in English: "Small/Medium Size". A label of the word alone is
    // static text, not table text, and keeps the catalog's "Body".
    if (std.mem.eql(u16, source, std.unicode.utf8ToUtf16LeStringLiteral("体型")))
        return std.unicode.utf8ToUtf16LeStringLiteral(" Size");
    return lookup(source);
}

/// Text the game assembles itself never equals a whole entry. Two shapes are resolved from
/// the entries that exist: parts joined by a literal "·" (how the game writes a middle dot
/// between a given and family name, or a Kibo's class and family), and numbers filled into a
/// "{0}" template. Returns null unless every part of the text is accounted for.
pub fn compose(source: []const u16, buffer: []u16) ?[]const u16 {
    if (source.len > 512) return null;
    const dot = std.unicode.utf8ToUtf16LeStringLiteral("\\xB7");
    if (std.mem.indexOf(u16, source, dot) == null) return fillNumbers(source, buffer);
    var length: usize = 0;
    var parts = std.mem.splitSequence(u16, source, dot);
    var first = true;
    while (parts.next()) |part| {
        if (!first) {
            if (buffer.len - length < dot.len) return null;
            @memcpy(buffer[length..][0..dot.len], dot);
            length += dot.len;
        }
        first = false;
        const rest = buffer[length..];
        if (lookupNative(part)) |english| {
            if (rest.len < english.len) return null;
            @memcpy(rest[0..english.len], english);
            length += english.len;
        } else if (fillNumbers(part, rest)) |english| {
            length += english.len;
        } else return null;
    }
    return buffer[0..length];
}

fn isDigit(unit: u16) bool {
    return unit >= '0' and unit <= '9';
}

/// Looks `source` up with each number replaced by "{0}", "{1}", ... and puts the numbers back
/// into the translation. Numbers inside rich-text tags, such as color codes, are left alone.
fn fillNumbers(source: []const u16, buffer: []u16) ?[]const u16 {
    var key: [600]u16 = undefined;
    var numbers: [10][]const u16 = undefined;
    var count: usize = 0;
    var length: usize = 0;
    var in_tag = false;
    var i: usize = 0;
    while (i < source.len) {
        const unit = source[i];
        if (unit == '<') in_tag = true;
        if (unit == '>') in_tag = false;
        if (in_tag or !isDigit(unit)) {
            if (length == key.len) return null;
            key[length] = unit;
            length += 1;
            i += 1;
            continue;
        }
        var end = i + 1;
        while (end < source.len and isDigit(source[end])) end += 1;
        if (end + 1 < source.len and source[end] == '.' and isDigit(source[end + 1])) {
            end += 2;
            while (end < source.len and isDigit(source[end])) end += 1;
        }
        if (count == numbers.len or key.len - length < 3) return null;
        key[length..][0..3].* = .{ '{', '0' + @as(u16, @intCast(count)), '}' };
        length += 3;
        numbers[count] = source[i..end];
        count += 1;
        i = end;
    }
    if (count == 0) return null;
    const template = lookupNative(key[0..length]) orelse return null;
    length = 0;
    i = 0;
    while (i < template.len) {
        var piece: []align(1) const u16 = template[i .. i + 1];
        var step: usize = 1;
        if (template[i] == '{' and i + 2 < template.len and isDigit(template[i + 1]) and template[i + 2] == '}') {
            const index = template[i + 1] - '0';
            if (index >= count) return null;
            piece = numbers[index];
            step = 3;
        }
        if (buffer.len - length < piece.len) return null;
        @memcpy(buffer[length..][0..piece.len], piece);
        length += piece.len;
        i += step;
    }
    return buffer[0..length];
}

/// Table text for display: `lookupTable`, then the narrow form of a shop tab name.
pub fn tableText(group: []const u16, source: []const u16, buffer: []u16) ?[]align(1) const u16 {
    const english = lookupTable(group, source) orelse return null;
    return tabLabel(group, english, buffer) orelse english;
}

/// The shop's bottom tabs draw the tab number and its ring a fixed distance left of the name's
/// centre, which suits a four-character Japanese name; an English name on one line is wide
/// enough to run over them. Names from that table are returned smaller, and on two lines when
/// long, which keeps them about as wide as the layout expects.
fn tabLabel(group: []const u16, name: []align(1) const u16, buffer: []u16) ?[]const u16 {
    const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
    if (!std.mem.eql(u16, group, utf16("mall_shop_group"))) return null;
    const style = utf16("<size=19><line-height=17>");
    if (name.len > 48 or buffer.len < style.len + name.len) return null;
    for (name) |unit| if (unit == '<' or unit == '\n' or unit >= 0x2e80) return null;
    @memcpy(buffer[0..style.len], style);
    const text = buffer[style.len..][0..name.len];
    @memcpy(text, name);
    if (name.len > 14) {
        // Break at the space that leaves the two lines closest in length.
        var best: ?usize = null;
        for (text, 0..) |unit, i| {
            if (unit != ' ') continue;
            if (best == null or @max(i, text.len - 1 - i) < @max(best.?, text.len - 1 - best.?)) best = i;
        }
        if (best) |i| text[i] = '\n';
    }
    return buffer[0 .. style.len + name.len];
}

const choice_line = 15;
const choice_limit = 30;

/// The game's choice buttons count characters: they force a line break after the fifteenth
/// and cut the text after the thirtieth, adding "...". That suits Japanese; English arrives
/// split in the middle of a word. Given text of that shape this returns it as it was before:
/// the break removed, and a cut text completed from the one translation that begins with what
/// is left of it. The text component then wraps it between words.
pub fn rejoinChoice(source: []const u16, buffer: []u16) ?[]const u16 {
    const dots = std.unicode.utf8ToUtf16LeStringLiteral("...");
    const cut = source.len == choice_limit + 1 + dots.len;
    if (source.len < choice_line + 2 or (source.len > choice_limit + 1 and !cut)) return null;
    if (source[choice_line] != '\n' or buffer.len < source.len) return null;
    if (cut and !std.mem.endsWith(u16, source, dots)) return null;
    for (source, 0..) |unit, i| {
        // Text that is still Japanese keeps the game's own layout.
        if (unit >= 0x2e80 or (unit == '\n' and i != choice_line)) return null;
    }
    @memcpy(buffer[0..choice_line], source[0..choice_line]);
    const rest = source[choice_line + 1 ..];
    @memcpy(buffer[choice_line..][0..rest.len], rest);
    const joined = buffer[0 .. source.len - 1];
    if (!cut) return joined;
    const whole = completion(joined[0..choice_limit]) orelse return joined;
    if (buffer.len < whole.len) return joined;
    @memcpy(buffer[0..whole.len], whole);
    return buffer[0..whole.len];
}

/// A date the game filled into a template: its English puts a no-break space on each side of
/// the slash ("{day}\u{a0}/\u{a0}{month}"), which marks the date here and still reads as "1 / 7"
/// where no hook sees it. The game writes the day and month as plain numbers and a template
/// cannot pad them, so this returns the text with two digits in each part and the spaces gone
/// ("01/07"). An unset birthday, a question mark in each part, becomes "??/??". Null when
/// `source` holds no such date.
pub fn padDate(source: []const u16, buffer: []u16) ?[]const u16 {
    const mark = [_]u16{ 0xa0, '/', 0xa0 };
    const Unit = struct {
        fn digit(unit: u16) bool {
            return unit >= '0' and unit <= '9';
        }
        fn unknown(unit: u16) bool {
            return unit == '?' or unit == 0xff1f;
        }
    };
    const at = std.mem.indexOf(u16, source, &mark) orelse return null;
    const after = at + mark.len;
    // Each part is one question mark, or one or two digits with no third beside them (a
    // longer number is not a day or a month).
    var first = at;
    if (first > 0 and Unit.unknown(source[first - 1])) first -= 1 else {
        while (first > 0 and at - first < 2 and Unit.digit(source[first - 1])) first -= 1;
        if (first > 0 and Unit.digit(source[first - 1])) return null;
    }
    var last = after;
    if (last < source.len and Unit.unknown(source[last])) last += 1 else {
        while (last < source.len and last - after < 2 and Unit.digit(source[last])) last += 1;
        if (last < source.len and Unit.digit(source[last])) return null;
    }
    if (first == at or last == after) return null;
    if (source.len > buffer.len) return null;
    @memcpy(buffer[0..first], source[0..first]);
    var length = first;
    for ([2][]const u16{ source[first..at], source[after..last] }, 0..) |digits, index| {
        if (index == 1) {
            buffer[length] = '/';
            length += 1;
        }
        if (digits.len == 1) {
            buffer[length] = if (Unit.unknown(digits[0])) '?' else '0';
            length += 1;
        }
        for (digits) |unit| {
            buffer[length] = if (unit == 0xff1f) '?' else unit;
            length += 1;
        }
    }
    const rest = source[last..];
    @memcpy(buffer[length..][0..rest.len], rest);
    return buffer[0 .. length + rest.len];
}

/// The one longer translation that begins with `start`, or null when there is none or several.
fn completion(start: []const u16) ?[]align(1) const u16 {
    const wanted = std.mem.sliceAsBytes(start);
    const count = number(u32, data, 8);
    var found: ?[]const u8 = null;
    for (0..count) |i| {
        const entry = header_size + i * entry_size;
        const target_len = number(u32, data, entry + 20);
        if (target_len <= wanted.len) continue;
        const target = data[number(u32, data, entry + 16)..][0..target_len];
        if (!std.mem.startsWith(u8, target, wanted)) continue;
        if (found) |other| {
            if (!std.mem.eql(u8, other, target)) return null;
        } else found = target;
    }
    const bytes = found orelse return null;
    const text: [*]align(1) const u16 = @ptrCast(bytes.ptr);
    return text[0 .. bytes.len / 2];
}

fn find(catalog: []const u8, source: []const u16) ?[]align(1) const u16 {
    const bytes = std.mem.sliceAsBytes(source);
    const wanted = hash(bytes);
    const count = number(u32, catalog, 8);
    var lo: usize = 0;
    var hi: usize = count;
    while (lo < hi) {
        const mid = lo + (hi - lo) / 2;
        if (number(u64, catalog, header_size + mid * entry_size) < wanted) lo = mid + 1 else hi = mid;
    }
    while (lo < count) : (lo += 1) {
        const entry = header_size + lo * entry_size;
        if (number(u64, catalog, entry) != wanted) break;
        const source_offset = number(u32, catalog, entry + 8);
        const source_len = number(u32, catalog, entry + 12);
        if (!std.mem.eql(u8, bytes, catalog[source_offset..][0..source_len])) continue;
        const target_offset = number(u32, catalog, entry + 16);
        const target_len = number(u32, catalog, entry + 20);
        const target: [*]align(1) const u16 = @ptrCast(catalog.ptr + target_offset);
        return target[0 .. target_len / 2];
    }
    return null;
}


const testing = std.testing;
const wide = std.unicode.utf8ToUtf16LeStringLiteral;

/// A catalog in the launcher's format, built the way the launcher builds it.
fn buildCatalog(allocator: std.mem.Allocator, pairs: []const [2][]const u16) ![]u8 {
    const Item = struct { key: u64, source: []const u16, english: []const u16 };
    var items = try allocator.alloc(Item, pairs.len);
    defer allocator.free(items);
    var text_size: usize = 0;
    for (pairs, 0..) |pair, i| {
        items[i] = .{ .key = hash(std.mem.sliceAsBytes(pair[0])), .source = pair[0], .english = pair[1] };
        text_size += (pair[0].len + pair[1].len) * 2;
    }
    std.mem.sort(Item, items, {}, struct {
        fn less(_: void, a: Item, b: Item) bool {
            return a.key < b.key;
        }
    }.less);
    const out = try allocator.alloc(u8, header_size + pairs.len * entry_size + text_size);
    @memcpy(out[0..8], "AZEN0001");
    std.mem.writeInt(u32, out[8..12], @intCast(pairs.len), .little);
    var at: usize = header_size + pairs.len * entry_size;
    for (items, 0..) |item, i| {
        const entry = out[header_size + i * entry_size ..][0..entry_size];
        std.mem.writeInt(u64, entry[0..8], item.key, .little);
        inline for (.{ .{ 8, "source" }, .{ 16, "english" } }) |field| {
            const bytes = std.mem.sliceAsBytes(@field(item, field[1]));
            std.mem.writeInt(u32, entry[field[0]..][0..4], @intCast(at), .little);
            std.mem.writeInt(u32, entry[field[0] + 4 ..][0..4], @intCast(bytes.len), .little);
            @memcpy(out[at..][0..bytes.len], bytes);
            at += bytes.len;
        }
    }
    return out;
}

fn expectText(expected: []const u16, found: ?[]align(1) const u16) !void {
    const text = found orelse return error.EntryNotFound;
    try testing.expectEqualSlices(u8, std.mem.sliceAsBytes(expected), std.mem.sliceAsBytes(text));
}

const sample = blk: {
    @setEvalBranchQuota(20_000); // the literals are converted at compile time
    break :blk [_][2][]const u16{
    .{ wide("ペイペイ"), wide("Peipei") },
    .{ wide("バッグ"), wide("Inventory") },
    .{ wide("{0}秒"), wide("{0} sec") },
    .{ wide("キボ小屋 {0}号"), wide("Kibo Hut No. {0}") },
    .{ wide("必要な水量：{0}/{1}"), wide("Water required: {0}/{1}") },
    .{ wide("シャル"), wide("Shalle") },
    .{ wide("エンシス"), wide("Ensis") },
    .{ wide("{month}月{day}日"), wide("{day}\u{a0}/\u{a0}{month}") },
    .{ wide("こんなにもらっていいの？"), wide("Are you sure I can have this much?") },
    .{ wide("空晶の凝縮"), wide("Sky Crystal Condensation") },
};
};

test "a catalog written like the launcher's resolves every entry, and only those" {
    const catalog = try buildCatalog(testing.allocator, &sample);
    defer testing.allocator.free(catalog);
    try check(catalog);
    try use(catalog, empty);
    defer use(empty, empty) catch unreachable;
    for (sample) |pair| try expectText(pair[1], lookup(pair[0]));
    try expectText(wide("Peipei"), lookupNative(wide("ペイペイ")));
    try testing.expect(lookup(wide("UNLISTED_UNKNOWN_TERM_TEST")) == null);
    try testing.expectEqual(@as(u32, sample.len), entries());
}

test "damaged catalogs are refused" {
    const catalog = try buildCatalog(testing.allocator, &sample);
    defer testing.allocator.free(catalog);
    try testing.expectError(error.BadCatalog, check(catalog[0..20]));
    try testing.expectError(error.BadCatalog, check("AZEN0002" ++ [_]u8{0} ** 4));
    const cut = catalog[0 .. catalog.len - 2]; // the last text runs past the end
    try testing.expectError(error.BadCatalog, check(cut));
    const unsorted = try testing.allocator.dupe(u8, catalog);
    defer testing.allocator.free(unsorted);
    @memcpy(unsorted[header_size..][0..8], &[_]u8{0xff} ** 8);
    try testing.expectError(error.BadCatalog, check(unsorted));
}

test "lines translated while the game runs come from the live catalog" {
    const main = try buildCatalog(testing.allocator, sample[0..2]);
    defer testing.allocator.free(main);
    const added = try buildCatalog(testing.allocator, &.{.{ wide("新しいイベント"), wide("New event") }});
    defer testing.allocator.free(added);
    try use(main, empty);
    defer use(empty, empty) catch unreachable;
    try testing.expect(lookup(wide("新しいイベント")) == null);
    const holder: []const u8 = added;
    try useLive(&holder);
    defer live.store(null, .release);
    try expectText(wide("New event"), lookup(wide("新しいイベント")));
    try expectText(wide("Peipei"), lookup(wide("ペイペイ"))); // the main catalog first
}

test "text the game assembles resolves from existing entries" {
    @setEvalBranchQuota(20_000); // the literals below are converted at compile time
    const catalog = try buildCatalog(testing.allocator, &sample);
    defer testing.allocator.free(catalog);
    try use(catalog, empty);
    defer use(empty, empty) catch unreachable;
    var buffer: [1024]u16 = undefined;
    const cases = [_]struct { source: []const u16, expected: []const u16 }{
        .{ .source = wide("15秒"), .expected = wide("15 sec") },
        .{ .source = wide("12.0秒"), .expected = wide("12.0 sec") },
        .{ .source = wide("キボ小屋 3号"), .expected = wide("Kibo Hut No. 3") },
        .{ .source = wide("必要な水量：20/100"), .expected = wide("Water required: 20/100") },
        .{ .source = wide("シャル\\xB7エンシス"), .expected = wide("Shalle\\xB7Ensis") },
    };
    for (cases) |case| {
        const found = compose(case.source, &buffer) orelse return error.EntryNotFound;
        try testing.expectEqualSlices(u16, case.expected, found);
    }
    for ([_][]const u16{ wide("UNLISTED_UNKNOWN 15"), wide("整理"), wide("シャル\\xB7UNLISTED_UNKNOWN") }) |source|
        try testing.expect(compose(source, &buffer) == null);
    try testing.expect(compose(wide("キボ小屋 3号"), buffer[0..5]) == null);
}

test "a birthday the game filled in is shown as day/month with two digits each" {
    const catalog = try buildCatalog(testing.allocator, &sample);
    defer testing.allocator.free(catalog);
    try use(catalog, empty);
    defer use(empty, empty) catch unreachable;
    var buffer: [256]u16 = undefined;
    try expectText(wide("{day}\u{a0}/\u{a0}{month}"), lookup(wide("{month}月{day}日")));
    try testing.expectEqualSlices(u16, wide("01/07"), padDate(wide("1\u{a0}/\u{a0}7"), &buffer).?);
    try testing.expectEqualSlices(u16, wide("??/??"), padDate(wide("？\u{a0}/\u{a0}？"), &buffer).?);
    for ([_][]const u16{ wide("1/7"), wide("1 / 7"), wide("100\u{a0}/\u{a0}200") }) |source|
        try testing.expect(padDate(source, &buffer) == null);
}

test "choice text the game split by character count is put back together" {
    const catalog = try buildCatalog(testing.allocator, &sample);
    defer testing.allocator.free(catalog);
    try use(catalog, empty);
    defer use(empty, empty) catch unreachable;
    var buffer: [1024]u16 = undefined;
    try testing.expectEqualSlices(u16, wide("You're not modest at all..."), rejoinChoice(wide("You're not mode\nst at all..."), &buffer).?);
    const whole = lookup(wide("こんなにもらっていいの？")).?;
    var cut: [34]u16 = undefined;
    @memcpy(cut[0..15], whole[0..15]);
    cut[15] = '\n';
    @memcpy(cut[16..31], whole[15..30]);
    @memcpy(cut[31..], wide("..."));
    const completed = rejoinChoice(&cut, &buffer).?;
    try testing.expectEqualSlices(u8, std.mem.sliceAsBytes(whole), std.mem.sliceAsBytes(completed));
}

test "shop tab names take the narrow form, other table text does not" {
    const catalog = try buildCatalog(testing.allocator, &sample);
    defer testing.allocator.free(catalog);
    try use(catalog, empty);
    defer use(empty, empty) catch unreachable;
    var buffer: [128]u16 = undefined;
    const narrow = tableText(wide("mall_shop_group"), wide("空晶の凝縮"), &buffer).?;
    try testing.expectEqualSlices(u8, std.mem.sliceAsBytes(wide("<size=19><line-height=17>Sky Crystal\nCondensation")), std.mem.sliceAsBytes(narrow));
    const plain = tableText(wide("mall_shop"), wide("空晶の凝縮"), &buffer).?;
    try testing.expectEqualSlices(u8, std.mem.sliceAsBytes(wide("Sky Crystal Condensation")), std.mem.sliceAsBytes(plain));
}
