//! Lets English skill descriptions break lines where English does.
//!
//! Two things the game does to this text suit Japanese and not English.
//!
//! 1. Where it builds a skill description, the game turns every space in it into a no-break
//!    space: in its Lua (`skillLevelTpl`, which the character skill pages use) and in
//!    TDSkillLevelTable.GetSkillDescribe and TDSkillEntryTable.BuildSkillDescribe. Japanese
//!    has few spaces and may break between any two characters, so nothing is lost. An
//!    English description becomes one unbreakable run. The text engine breaks such a run at
//!    a no-break space only as a last resort, and prefers any real break point, however
//!    early in the line it is.
//!
//! 2. Its hypertext label (LHyperText.ProcessImageTags) swaps each `<img .../>` tag for an
//!    invisible placeholder that it lays the picture over, and puts a zero-width space, a
//!    real break point, before and after the placeholder.
//!
//! Together: the only real break points in an English description were the ones around its
//!    icons, so a line ended at an icon with half the width unused, and with the icon on one
//!    line and the name it marks ("[icon]Fire Sigil") on the next.
//!
//! `fix` makes the no-break spaces ordinary spaces again, and the zero-width space after
//! each icon a word joiner, which is as invisible but is not a break point. A line may still
//! end before an icon, at the zero-width space the game puts there. Both changes keep the
//! length of the text, so the positions the label recorded for its pictures still hold.
//!
//! This file adds no hook. The text setter the patch already replaces for translation
//! (ui_english.zig) hands the engine a changed copy while English is shown; it sees the
//! text last, after the game has built it. It cannot be done in the translation itself: the
//! spaces are replaced after the translation is looked up, and a `<nobr>` tag around icon
//! and name does not hold, because the placeholder has a `<nobr>` of its own, the tag does
//! not nest, and so an outer one ends with it.
const std = @import("std");

const space = 0x20;
const no_break_space = 0xa0;
const zero_width_space = 0x200b;
const word_joiner = 0x2060;
/// How the game ends each icon placeholder; the zero-width space in question comes next.
const placeholder_end = std.unicode.utf8ToUtf16LeStringLiteral("</mspace></color></nobr>");

/// Whether the unit at `index` is the zero-width space that follows an icon placeholder.
fn followsIcon(text: []const u16, index: usize) bool {
    if (text[index] != zero_width_space or index < placeholder_end.len) return false;
    return std.mem.eql(u16, text[index - placeholder_end.len .. index], placeholder_end);
}

/// Whether `fix` has anything to change in `text`. Never for text with Japanese in it: a
/// description with no translation keeps what the game gave it.
pub fn needed(text: []const u16) bool {
    var found = false;
    for (text, 0..) |unit, index| {
        // Kana or a CJK ideograph.
        if ((unit >= 0x3040 and unit <= 0x30ff) or (unit >= 0x4e00 and unit <= 0x9fff)) return false;
        if (unit == no_break_space or followsIcon(text, index)) found = true;
    }
    return found;
}

/// Turns the no-break spaces of `text` into spaces and the zero-width space after each icon
/// placeholder into a word joiner. For text that `needed` accepted, in a copy the caller owns.
pub fn fix(text: []u16) void {
    for (text, 0..) |*unit, index| {
        if (unit.* == no_break_space) {
            unit.* = space;
        } else if (followsIcon(text, index)) {
            unit.* = word_joiner;
        }
    }
}

const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;

fn expectFixed(comptime before: []const u8, comptime after: []const u8) !void {
    const built = utf16(before);
    try std.testing.expect(needed(built));
    var text: [built.len]u16 = undefined;
    @memcpy(&text, built);
    fix(&text);
    try std.testing.expectEqualSlices(u16, utf16(after), &text);
    try std.testing.expect(!needed(&text));
}

test "an English description gets its spaces back" {
    try expectFixed(
        "Deals\u{a0}172%\u{a0}of\u{a0}ATK\u{a0}as\u{a0}<color=#d25556>Fire\u{a0}DMG</color>.",
        "Deals 172% of ATK as <color=#d25556>Fire DMG</color>.",
    );
}

test "an icon stays with the word after it" {
    // As the label builds it: a break point, the placeholder, a break point, then the name.
    try expectFixed(
        "consume\u{a0}1\u{a0}\u{200b}<nobr><color=#00000000><mspace=14.8512px>..</mspace></color></nobr>\u{200b}<color=#d25556>Fire\u{a0}Sigil</color>",
        "consume 1 \u{200b}<nobr><color=#00000000><mspace=14.8512px>..</mspace></color></nobr>\u{2060}<color=#d25556>Fire Sigil</color>",
    );
    try expectFixed(
        "\u{200b}<nobr><color=#00000000><mspace=14px>..</mspace></color></nobr>\u{200b}Fire Sigil",
        "\u{200b}<nobr><color=#00000000><mspace=14px>..</mspace></color></nobr>\u{2060}Fire Sigil",
    );
}

test "text still in Japanese is left alone" {
    try std.testing.expect(!needed(utf16("攻撃力の\u{a0}172%\u{a0}分のダメージ")));
    try std.testing.expect(!needed(utf16("</mspace></color></nobr>\u{200b}火の刻印")));
}

test "ordinary text needs nothing" {
    try std.testing.expect(!needed(utf16("")));
    try std.testing.expect(!needed(utf16("Deals 172% of ATK.")));
    // A zero-width space that follows no placeholder is the game's own break point.
    try std.testing.expect(!needed(utf16("\u{200b}")));
    try std.testing.expect(!needed(utf16("</nobr>\u{200b}A zero-width space\u{200b}elsewhere.")));
}
