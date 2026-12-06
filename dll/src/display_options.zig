//! Optional standalone settings read from azur-en-patch.ini beside the patch DLL.
const std = @import("std");

pub const Font = enum { default, CrimsonPro, Alegreya, Lora, Fraunces, AlegreyaSans, YsabeauOffice, ProzaLibre, SourceSans3, Cabin };

/// The language switch key when the settings turn it on without naming one: F9.
pub const default_key: u32 = 0x78;

/// A short text kept by value: the settings are parsed from a buffer that is gone once
/// they have been read. A value longer than `capacity` bytes is not taken.
pub fn Text(comptime capacity: usize) type {
    return struct {
        bytes: [capacity]u8 = undefined,
        len: usize = 0,

        pub fn slice(self: *const @This()) []const u8 {
            return self.bytes[0..self.len];
        }

        fn set(self: *@This(), value: []const u8) void {
            if (value.len > capacity) return;
            @memcpy(self.bytes[0..value.len], value);
            self.len = value.len;
        }
    };
}

pub const Options = struct {
    debug: ?bool = null,
    font: Font = .default,
    /// A font installed in Windows to draw English text with in place of `font`: its file,
    /// and the names it may go by, likeliest first with `|` between them, as UTF-8. Empty
    /// when the bundled font is drawn.
    font_file: Text(520) = .{},
    font_name: Text(400) = .{},
    /// The language switch key chosen in the launcher, as a Windows virtual-key code.
    key: ?u32 = null,

    /// The key to watch: 0 when the settings turn the switch off, the chosen key (F9 if none
    /// was chosen) when they turn it on, and `fallback`, the build's key, when they say
    /// neither; a chosen key then replaces the build's key but does not turn the switch on.
    pub fn hotkey(self: Options, fallback: u32) u32 {
        const enabled = self.debug orelse return if (fallback == 0) 0 else self.key orelse fallback;
        return if (enabled) self.key orelse default_key else 0;
    }
};

pub fn parse(input: []const u8) Options {
    var result: Options = .{};
    const text = if (std.mem.startsWith(u8, input, "\xef\xbb\xbf")) input[3..] else input;
    var lines = std.mem.splitScalar(u8, text, '\n');
    while (lines.next()) |raw| {
        const line = std.mem.trim(u8, raw, " \t\r");
        if (line.len == 0 or line[0] == '#' or line[0] == ';') continue;
        const equals = std.mem.indexOfScalar(u8, line, '=') orelse continue;
        const key = std.mem.trim(u8, line[0..equals], " \t");
        const value = std.mem.trim(u8, line[equals + 1 ..], " \t");
        if (std.mem.eql(u8, key, "debug")) {
            if (std.mem.eql(u8, value, "true")) result.debug = true;
            if (std.mem.eql(u8, value, "false")) result.debug = false;
        } else if (std.mem.eql(u8, key, "font")) {
            if (std.meta.stringToEnum(Font, value)) |font| result.font = font;
        } else if (std.mem.eql(u8, key, "fontfile")) {
            result.font_file.set(value);
        } else if (std.mem.eql(u8, key, "fontname")) {
            result.font_name.set(value);
        } else if (std.mem.eql(u8, key, "hotkey")) {
            // Decimal or 0x hex; virtual-key codes run from 1 to 0xfe.
            const code = std.fmt.parseInt(u32, value, 0) catch continue;
            if (code >= 1 and code <= 0xfe) result.key = code;
        }
    }
    return result;
}

test "runtime choices override the hotkey and accept each supported font" {
    try std.testing.expectEqual(@as(u32, 0x78), parse("debug=true").hotkey(0));
    try std.testing.expectEqual(@as(u32, 0), parse("debug=false").hotkey(0x78));
    try std.testing.expectEqual(@as(u32, 0x77), parse("debug=true\nhotkey=0x77").hotkey(0));
    try std.testing.expectEqual(@as(u32, 0x77), parse("debug=true\nhotkey=119").hotkey(0));
    try std.testing.expectEqual(@as(u32, 0), parse("debug=false\nhotkey=0x77").hotkey(0x78));
    try std.testing.expectEqual(@as(u32, 0x77), parse("hotkey=0x77").hotkey(0x78));
    try std.testing.expectEqual(@as(u32, 0), parse("hotkey=0x77").hotkey(0));
    inline for (.{ "CrimsonPro", "Alegreya", "Lora", "Fraunces", "AlegreyaSans", "YsabeauOffice", "ProzaLibre", "SourceSans3", "Cabin" }) |name| {
        try std.testing.expectEqual(std.meta.stringToEnum(Font, name).?, parse("font=" ++ name).font);
    }
}

test "a Windows font is given by its file and its family name" {
    const options = parse("font=CrimsonPro\nfontfile=C:\\Windows\\Fonts\\georgia.ttf\r\nfontname=Palatino Linotype|Palatino\n");
    try std.testing.expectEqualStrings("C:\\Windows\\Fonts\\georgia.ttf", options.font_file.slice());
    try std.testing.expectEqualStrings("Palatino Linotype|Palatino", options.font_name.slice());
    try std.testing.expectEqual(Font.CrimsonPro, options.font);
    const bundled = parse("font=Lora");
    try std.testing.expectEqualStrings("", bundled.font_file.slice());
    try std.testing.expectEqualStrings("", bundled.font_name.slice());
    const too_long = parse("fontfile=" ++ "a" ** 521);
    try std.testing.expectEqualStrings("", too_long.font_file.slice());
}

test "absent or invalid settings retain build defaults" {
    const options = parse("debug=maybe\nfont=../../other.ttf\nunknown=true\nmalformed");
    try std.testing.expectEqual(@as(?bool, null), options.debug);
    try std.testing.expectEqual(Font.default, options.font);
    try std.testing.expectEqual(@as(u32, 0x79), options.hotkey(0x79));
    inline for (.{ "0", "0xff", "300", "F9", "-1", "" }) |value| {
        try std.testing.expectEqual(@as(?u32, null), parse("hotkey=" ++ value).key);
        try std.testing.expectEqual(@as(u32, 0x78), parse("debug=true\nhotkey=" ++ value).hotkey(0));
    }
}

test "Windows BOM, comments, whitespace and CRLF are accepted" {
    const options = parse("\xef\xbb\xbf# display options\r\n debug = false \r\n font = Lora\r\n");
    try std.testing.expectEqual(@as(?bool, false), options.debug);
    try std.testing.expectEqual(Font.Lora, options.font);
}
