//! Per-process hook acknowledgement beside the DLL. Embedded library users need not enable it.
const std = @import("std");
extern "kernel32" fn GetModuleFileNameW(?*anyopaque, [*]u16, u32) callconv(.winapi) u32;
extern "kernel32" fn GetCurrentProcessId() callconv(.winapi) u32;
extern "kernel32" fn AcquireSRWLockExclusive(*usize) callconv(.winapi) void;
extern "kernel32" fn ReleaseSRWLockExclusive(*usize) callconv(.winapi) void;
extern "c" fn _wfopen([*:0]const u16, [*:0]const u16) ?*anyopaque;
extern "c" fn fwrite([*]const u8, usize, usize, *anyopaque) usize;
extern "c" fn fclose(*anyopaque) i32;

var path: [600:0]u16 = undefined;
var enabled = false;
var mutex: usize = 0;
var state: []const u8 = "waiting";
var failure: []const u8 = "";
var warnings: [8][]const u8 = undefined;
var warning_count: usize = 0;

pub fn init(module: ?*anyopaque) void {
    const length = GetModuleFileNameW(module, &path, 512);
    if (length == 0 or length >= 512) return;
    var directory: usize = length;
    while (directory > 0 and path[directory - 1] != '\\') directory -= 1;
    var name_buffer: [64]u8 = undefined;
    const name = std.fmt.bufPrint(&name_buffer, "ap-english-status-{d}.json", .{GetCurrentProcessId()}) catch return;
    for (name, 0..) |byte, i| path[directory + i] = byte;
    path[directory + name.len] = 0;
    enabled = true;
    write();
}

fn write() void {
    // All codes are fixed ASCII identifiers supplied by the patch, never game/user text.
    var buffer: [1024]u8 = undefined;
    var position: usize = 0;
    const header = std.fmt.bufPrint(&buffer, "{{\"application\":\"ap-english-status-v1\",\"pid\":{d},\"state\":\"{s}\",\"code\":\"{s}\",\"warnings\":[", .{ GetCurrentProcessId(), state, failure }) catch return;
    position += header.len;
    for (warnings[0..warning_count], 0..) |code, i| {
        const entry = std.fmt.bufPrint(buffer[position..], "{s}\"{s}\"", .{ if (i == 0) "" else ",", code }) catch return;
        position += entry.len;
    }
    @memcpy(buffer[position..][0..3], "]}\n");
    position += 3;
    const file = _wfopen(&path, std.unicode.utf8ToUtf16LeStringLiteral("wb")) orelse return;
    defer _ = fclose(file);
    _ = fwrite(&buffer, 1, position, file);
}

pub fn ready() void {
    if (!enabled) return;
    AcquireSRWLockExclusive(&mutex);
    defer ReleaseSRWLockExclusive(&mutex);
    state = "ready";
    write();
}

pub fn fail(code: []const u8) void {
    if (!enabled) return;
    AcquireSRWLockExclusive(&mutex);
    defer ReleaseSRWLockExclusive(&mutex);
    state = "error";
    failure = code;
    write();
}

pub fn warn(code: []const u8) void {
    if (!enabled) return;
    AcquireSRWLockExclusive(&mutex);
    defer ReleaseSRWLockExclusive(&mutex);
    for (warnings[0..warning_count]) |existing| if (std.mem.eql(u8, existing, code)) return;
    if (warning_count == warnings.len) return;
    warnings[warning_count] = code;
    warning_count += 1;
    write();
}
