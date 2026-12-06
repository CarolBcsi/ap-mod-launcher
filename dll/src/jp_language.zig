//! Switch between the English overlay and the game's own Japanese text while it runs.
//!
//! A hotkey flips the choice and a small label near the top of the game window names the new
//! language for a moment. The label is a separate topmost window that never takes focus or
//! mouse input; if it cannot be created the switch still works and nothing is shown. The
//! choice is saved next to the game executable and read at the next start. Only text the game
//! sets after the switch changes; a screen that is already open keeps its text until the game
//! redraws it.
const std = @import("std");

const Handle = ?*anyopaque;
const Rect = extern struct { left: i32, top: i32, right: i32, bottom: i32 };
const Message = extern struct { window: Handle, message: u32, w: usize, l: isize, time: u32, x: i32, y: i32, private: u32 };

extern "kernel32" fn CreateThread(?*anyopaque, usize, *const fn (?*anyopaque) callconv(.winapi) u32, ?*anyopaque, u32, ?*u32) callconv(.winapi) Handle;
extern "kernel32" fn CloseHandle(*anyopaque) callconv(.winapi) i32;
extern "kernel32" fn GetCurrentProcessId() callconv(.winapi) u32;
extern "kernel32" fn GetModuleFileNameW(Handle, [*]u16, u32) callconv(.winapi) u32;
extern "kernel32" fn GetModuleHandleW(?[*:0]const u16) callconv(.winapi) Handle;
extern "kernel32" fn Sleep(u32) callconv(.winapi) void;
extern "user32" fn GetAsyncKeyState(i32) callconv(.winapi) i16;
extern "user32" fn GetForegroundWindow() callconv(.winapi) Handle;
extern "user32" fn GetWindowThreadProcessId(Handle, ?*u32) callconv(.winapi) u32;
extern "user32" fn GetWindowRect(Handle, *Rect) callconv(.winapi) i32;
extern "user32" fn GetDpiForWindow(Handle) callconv(.winapi) u32;
extern "user32" fn CreateWindowExW(u32, [*:0]const u16, ?[*:0]const u16, u32, i32, i32, i32, i32, Handle, Handle, Handle, ?*anyopaque) callconv(.winapi) Handle;
extern "user32" fn SetLayeredWindowAttributes(Handle, u32, u8, u32) callconv(.winapi) i32;
extern "user32" fn SetWindowTextW(Handle, [*:0]const u16) callconv(.winapi) i32;
extern "user32" fn SetWindowPos(Handle, Handle, i32, i32, i32, i32, u32) callconv(.winapi) i32;
extern "user32" fn ShowWindow(Handle, i32) callconv(.winapi) i32;
extern "user32" fn SendMessageW(Handle, u32, usize, isize) callconv(.winapi) isize;
extern "user32" fn PeekMessageW(*Message, Handle, u32, u32, u32) callconv(.winapi) i32;
extern "user32" fn DispatchMessageW(*const Message) callconv(.winapi) isize;
extern "gdi32" fn CreateFontW(i32, i32, i32, i32, i32, u32, u32, u32, u32, u32, u32, u32, u32, [*:0]const u16) callconv(.winapi) Handle;
extern "c" fn _wfopen([*:0]const u16, [*:0]const u16) ?*anyopaque;
extern "c" fn fread([*]u8, usize, usize, *anyopaque) usize;
extern "c" fn fwrite([*]const u8, usize, usize, *anyopaque) usize;
extern "c" fn fclose(*anyopaque) i32;

const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
const state_file_name = utf16("azur-en-patch-language.txt");
/// Earlier builds saved the choice under this name. It is read when the current file does not
/// exist yet, so an update keeps the player's choice; it is never written.
const earlier_state_file_name = utf16("azurepro-language.txt");
const poll_milliseconds = 40;
const label_milliseconds = 1400;

var english = std.atomic.Value(bool).init(true);
var state_path: [600:0]u16 = undefined;
var earlier_state_path: [600:0]u16 = undefined;
var state_path_known = false;
var toggle_key: i32 = 0;
var label: Handle = null;
var label_failed = false;
var label_ticks: u32 = 0;

/// True while text should be translated.
pub fn isEnglish() bool {
    return english.load(.monotonic);
}

fn save(value: bool) void {
    if (!state_path_known) return;
    const file = _wfopen(&state_path, utf16("wb")) orelse return;
    defer _ = fclose(file);
    const text: []const u8 = if (value) "english\r\n" else "japanese\r\n";
    _ = fwrite(text.ptr, 1, text.len, file);
}

fn load() void {
    if (!state_path_known) return;
    const file = _wfopen(&state_path, utf16("rb")) orelse _wfopen(&earlier_state_path, utf16("rb")) orelse return;
    defer _ = fclose(file);
    var first: [1]u8 = undefined;
    if (fread(&first, 1, 1, file) == 1 and (first[0] == 'j' or first[0] == 'J')) english.store(false, .monotonic);
}

/// The game window when it is in the foreground, otherwise null.
pub fn focusedGameWindow() Handle {
    const window = GetForegroundWindow() orelse return null;
    var process: u32 = 0;
    _ = GetWindowThreadProcessId(window, &process);
    return if (process == GetCurrentProcessId()) window else null;
}

fn showLabel(game: Handle, value: bool) void {
    if (label_failed) return;
    const dpi: i32 = @intCast(@max(96, GetDpiForWindow(game)));
    if (label == null) {
        const topmost = 0x8;
        const click_through = 0x20;
        const tool_window = 0x80; // no taskbar button
        const layered = 0x80000;
        const never_activate = 0x08000000;
        const popup = 0x80000000;
        const centered_text = 0x1 | 0x200; // SS_CENTER | SS_CENTERIMAGE
        label = CreateWindowExW(topmost | click_through | tool_window | layered | never_activate, utf16("STATIC"), null, popup | centered_text, 0, 0, 0, 0, null, null, GetModuleHandleW(null), null);
        if (label == null) {
            label_failed = true;
            return;
        }
        const alpha_only = 0x2;
        _ = SetLayeredWindowAttributes(label, 0, 215, alpha_only);
        const semibold = 600;
        const clear_type = 5;
        if (CreateFontW(-@divTrunc(15 * dpi, 72), 0, 0, 0, semibold, 0, 0, 0, 1, 0, 0, clear_type, 0, utf16("Segoe UI"))) |font| {
            const set_font = 0x30;
            _ = SendMessageW(label, set_font, @intFromPtr(font), 1);
        }
    }
    var bounds: Rect = undefined;
    if (GetWindowRect(game, &bounds) == 0) return;
    const width = @divTrunc(190 * dpi, 96);
    const height = @divTrunc(40 * dpi, 96);
    const x = bounds.left + @divTrunc(bounds.right - bounds.left - width, 2);
    const y = bounds.top + @divTrunc(bounds.bottom - bounds.top, 12);
    _ = SetWindowTextW(label, if (value) utf16("English") else utf16("Japanese"));
    const above_everything: Handle = @ptrFromInt(@as(usize, @bitCast(@as(isize, -1)))); // HWND_TOPMOST
    const no_activate = 0x10;
    const show = 0x40;
    _ = SetWindowPos(label, above_everything, x, y, width, height, no_activate | show);
    label_ticks = label_milliseconds / poll_milliseconds;
}

fn watch(_: ?*anyopaque) callconv(.winapi) u32 {
    var was_down = false;
    while (true) {
        Sleep(poll_milliseconds);
        // The label is created on this thread, so its messages are handled here.
        var message: Message = undefined;
        const remove = 1;
        while (PeekMessageW(&message, null, 0, 0, remove) != 0) _ = DispatchMessageW(&message);
        if (label_ticks > 0) {
            label_ticks -= 1;
            const hide = 0;
            if (label_ticks == 0) _ = ShowWindow(label, hide);
        }
        const down = GetAsyncKeyState(toggle_key) < 0;
        defer was_down = down;
        if (!down or was_down) continue;
        const game = focusedGameWindow() orelse continue;
        const value = !isEnglish();
        english.store(value, .monotonic);
        save(value);
        showLabel(game, value);
    }
}

/// Reads the saved choice and starts watching `key` (a Windows virtual-key code; 0 disables the hotkey).
pub fn init(key: u32) void {
    var exe: [512]u16 = undefined;
    const length = GetModuleFileNameW(null, &exe, exe.len);
    if (length > 0 and length < exe.len) {
        var directory: usize = length;
        while (directory > 0 and exe[directory - 1] != '\\') directory -= 1;
        @memcpy(state_path[0..directory], exe[0..directory]);
        @memcpy(state_path[directory..][0..state_file_name.len], state_file_name);
        state_path[directory + state_file_name.len] = 0;
        @memcpy(earlier_state_path[0..directory], exe[0..directory]);
        @memcpy(earlier_state_path[directory..][0..earlier_state_file_name.len], earlier_state_file_name);
        earlier_state_path[directory + earlier_state_file_name.len] = 0;
        state_path_known = true;
    }
    load();
    if (key == 0 or key > 0xfe) return;
    toggle_key = @intCast(key);
    if (CreateThread(null, 0, &watch, null, 0, null)) |thread| _ = CloseHandle(thread);
}
