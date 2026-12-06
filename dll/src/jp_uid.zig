//! Hides the player's UID, which the game draws in a corner of the screen beside the
//! connection indicator. The proxy DLL does this unless `hide_uid` is false in config.zon;
//! a launcher decides for itself whether to call `install`.
//!
//! The indicator refreshes its UID text every two seconds. That refresh is replaced by one
//! that switches the text's object off, so the UID never appears and the connection
//! indicator next to it is left alone.
const std = @import("std");

extern fn MH_CreateHook(*anyopaque, *const anyopaque, *?*anyopaque) callconv(.winapi) i32;
extern fn MH_EnableHook(*anyopaque) callconv(.winapi) i32;

const Method = ?*const anyopaque;
const refresh_rva = 0x35f44c0; // ModuleNetworkInfoView.RefreshUidText
const same_object_rva = 0xd0e6b50; // UnityEngine.Object.op_Equality
const game_object_rva = 0xd0dcab0; // UnityEngine.Component.get_gameObject
const set_active_rva = 0xd0e00a0; // UnityEngine.GameObject.SetActive
const uid_text_offset = 0x40; // ModuleNetworkInfoView.m_txtUid

var base: usize = 0;
var original_refresh: ?*anyopaque = null;

fn refresh(view: *anyopaque, _: Method) callconv(.c) void {
    const text = @as(*align(1) const ?*anyopaque, @ptrFromInt(@intFromPtr(view) + uid_text_offset)).* orelse return;
    // A destroyed engine object still has a managed shell; ask the engine, as the game does.
    const same_object: *const fn (?*anyopaque, ?*anyopaque, Method) callconv(.c) bool = @ptrFromInt(base + same_object_rva);
    if (same_object(text, null, null)) return;
    const game_object: *const fn (*anyopaque, Method) callconv(.c) ?*anyopaque = @ptrFromInt(base + game_object_rva);
    const set_active: *const fn (*anyopaque, bool, Method) callconv(.c) void = @ptrFromInt(base + set_active_rva);
    set_active(game_object(text, null) orelse return, false, null);
}

/// Needs the hook library initialized. Exact supported JP artifact only.
pub fn install(module_base: usize) !void {
    base = module_base;
    const guards = .{
        .{ refresh_rva, "\x48\x89\x54\x24\x10\x53\x48\x83\xec\x30\x80\x3d\x5c\x1d\x1f\x0e\x00\x48\x8b\xd9\x75\x4f\x48\x8d" },
        .{ same_object_rva, "\x48\x89\x5c\x24\x08\x57\x48\x83\xec\x20\x80\x3d\x06\xf6\x75\x04\x00\x48\x8b\xfa\x48\x8b\xd9\x75" },
        .{ game_object_rva, "\x40\x53\x48\x83\xec\x20\x48\x8b\x05\x33\x93\x76\x04\x48\x8b\xd9\x48\x85\xc0\x75\x13\x48\x8d\x0d" },
        .{ set_active_rva, "\x48\x89\x5c\x24\x08\x57\x48\x83\xec\x20\x48\x8b\x05\x47\x5e\x76\x04\x0f\xb6\xda\x48\x8b\xf9\x48" },
    };
    inline for (guards) |guard| {
        const actual: [*]const u8 = @ptrFromInt(base + guard[0]);
        if (!std.mem.eql(u8, actual[0..guard[1].len], guard[1])) return error.UnsupportedUidDisplay;
    }
    const target: *anyopaque = @ptrFromInt(base + refresh_rva);
    if (MH_CreateHook(target, &refresh, &original_refresh) != 0 or MH_EnableHook(target) != 0)
        return error.UidHookFailed;
}
