//! One translator per game process.
//!
//! The launcher and the proxy DLL (proxy-jp.zig) install the same text hooks. If both are
//! present in one game folder, whichever asks first does the translating and the other
//! stays out, so text is never hooked twice.
const std = @import("std");

extern "kernel32" fn CreateMutexW(?*anyopaque, i32, [*:0]const u16) callconv(.winapi) ?*anyopaque;
extern "kernel32" fn GetCurrentProcessId() callconv(.winapi) u32;
extern "kernel32" fn GetLastError() callconv(.winapi) u32;

/// True for the first caller in this process, false for any later one.
pub fn claim() bool {
    const prefix = std.unicode.utf8ToUtf16LeStringLiteral("Local\\azurepro-english-text-");
    var name: [prefix.len + 11:0]u16 = undefined;
    @memcpy(name[0..prefix.len], prefix);
    var digits: [10]u8 = undefined;
    const text = std.fmt.bufPrint(&digits, "{d}", .{GetCurrentProcessId()}) catch unreachable;
    for (text, 0..) |digit, i| name[prefix.len + i] = digit;
    name[prefix.len + text.len] = 0;
    // The handle is kept for the life of the process on purpose.
    const handle = CreateMutexW(null, 0, &name);
    const error_already_exists = 183;
    return handle != null and GetLastError() != error_already_exists;
}
