//! The files the launcher writes beside the DLL, and the one the DLL writes for it:
//!
//!   ap-english-jp.bin          the game's text, from the launcher's translation database
//!   ap-english-native-jp.bin   the account and payment screens (the publisher's SDK)
//!   ap-english-live-jp.bin     lines translated while the game runs (may appear later)
//!   ap-english-missing.utf16   text the game showed without English, for the launcher to
//!                              translate: UTF-16LE, each text ended by a 0 unit
//!
//! The catalogs' format is described in english-jp.zig. The first two are read once before
//! the hooks go in; a thread reads the live one again whenever its size or time changes.
const std = @import("std");
const catalog = @import("english-jp.zig");

extern "kernel32" fn GetModuleFileNameW(?*anyopaque, [*]u16, u32) callconv(.winapi) u32;
extern "kernel32" fn CreateFileW([*:0]const u16, u32, u32, ?*anyopaque, u32, u32, ?*anyopaque) callconv(.winapi) ?*anyopaque;
extern "kernel32" fn GetFileSizeEx(*anyopaque, *i64) callconv(.winapi) i32;
extern "kernel32" fn ReadFile(*anyopaque, [*]u8, u32, *u32, ?*anyopaque) callconv(.winapi) i32;
extern "kernel32" fn CloseHandle(*anyopaque) callconv(.winapi) i32;
extern "kernel32" fn GetFileAttributesExW([*:0]const u16, u32, *FileData) callconv(.winapi) i32;
extern "kernel32" fn CreateThread(?*anyopaque, usize, *const fn (?*anyopaque) callconv(.winapi) u32, ?*anyopaque, u32, ?*u32) callconv(.winapi) ?*anyopaque;
extern "kernel32" fn Sleep(u32) callconv(.winapi) void;

const FileData = extern struct {
    attributes: u32,
    created: [2]u32,
    accessed: [2]u32,
    written: [2]u32,
    size_high: u32,
    size_low: u32,
};

pub const main_name = "ap-english-jp.bin";
pub const native_name = "ap-english-native-jp.bin";
pub const live_name = "ap-english-live-jp.bin";
pub const missing_name = "ap-english-missing.utf16";
/// Catalogs larger than this are refused (the game's whole text is about 25 MB).
const max_size = 512 * 1024 * 1024;
const invalid_handle = std.math.maxInt(usize);

var directory: [600]u16 = undefined;
var directory_len: usize = 0;

/// Finds the folder the DLL `module` was loaded from. False if Windows does not say.
pub fn init(module: ?*anyopaque) bool {
    const length = GetModuleFileNameW(module, &directory, 512);
    if (length == 0 or length >= 512) return false;
    var end: usize = length;
    while (end > 0 and directory[end - 1] != '\\') end -= 1;
    directory_len = end;
    return true;
}

/// The full path of `name` (ASCII) beside the DLL, in `out`.
pub fn path(name: []const u8, out: *[600:0]u16) [*:0]const u16 {
    @memcpy(out[0..directory_len], directory[0..directory_len]);
    for (name, 0..) |byte, i| out[directory_len + i] = byte;
    out[directory_len + name.len] = 0;
    return out;
}

/// The whole file, in memory that stays allocated; null if it cannot be read.
fn readFile(file: [*:0]const u16) ?[]u8 {
    const generic_read = 0x80000000;
    const share_all = 0x7; // read, write and delete: the launcher may replace it meanwhile
    const open_existing = 3;
    const handle = CreateFileW(file, generic_read, share_all, null, open_existing, 0x80, null) orelse return null;
    if (@intFromPtr(handle) == invalid_handle) return null;
    defer _ = CloseHandle(handle);
    var size: i64 = 0;
    if (GetFileSizeEx(handle, &size) == 0 or size <= 0 or size > max_size) return null;
    const buffer = std.heap.page_allocator.alloc(u8, @intCast(size)) catch return null;
    var done: usize = 0;
    while (done < buffer.len) {
        var got: u32 = 0;
        const want: u32 = @intCast(@min(buffer.len - done, 1 << 30));
        if (ReadFile(handle, buffer[done..].ptr, want, &got, null) == 0 or got == 0) {
            std.heap.page_allocator.free(buffer);
            return null;
        }
        done += got;
    }
    return buffer;
}

/// Reads the game's and the native screens' catalogs; false (nothing changed) if either is
/// missing or damaged.
pub fn load() bool {
    var buffer: [600:0]u16 = undefined;
    const main = readFile(path(main_name, &buffer)) orelse return false;
    const native = readFile(path(native_name, &buffer)) orelse {
        std.heap.page_allocator.free(main);
        return false;
    };
    catalog.use(main, native) catch {
        std.heap.page_allocator.free(main);
        std.heap.page_allocator.free(native);
        return false;
    };
    return true;
}

fn stampOf(file: [*:0]const u16) ?[3]u32 {
    var info: FileData = undefined;
    if (GetFileAttributesExW(file, 0, &info) == 0) return null;
    return .{ info.written[0], info.written[1], info.size_low };
}

/// One look at the live catalog: read again if it changed since `seen`.
fn refreshLive(file: [*:0]const u16, seen: *?[3]u32) void {
    const stamp = stampOf(file) orelse return;
    if (seen.*) |old| if (std.mem.eql(u32, &old, &stamp)) return;
    const bytes = readFile(file) orelse return;
    const holder = std.heap.page_allocator.create([]const u8) catch {
        std.heap.page_allocator.free(bytes);
        return;
    };
    holder.* = bytes;
    catalog.useLive(holder) catch {
        std.heap.page_allocator.destroy(holder);
        std.heap.page_allocator.free(bytes);
        return; // being written: tried again on the next look
    };
    seen.* = stamp;
}

fn watchLive(_: ?*anyopaque) callconv(.winapi) u32 {
    var buffer: [600:0]u16 = undefined;
    const file = path(live_name, &buffer);
    var seen: ?[3]u32 = null;
    while (true) {
        refreshLive(file, &seen);
        Sleep(2000);
    }
}

/// Starts the thread that keeps the live catalog current, for as long as the game runs.
pub fn watch() void {
    if (CreateThread(null, 0, &watchLive, null, 0, null)) |thread| _ = CloseHandle(thread);
}
