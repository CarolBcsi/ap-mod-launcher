//! Builds the English patch two ways from the same sources:
//!
//!   zig build        ap-english.dll, for a DLL loader (see src/proxy-jp.zig)
//!   zig build dll    the same, and nothing else
//!   zig build test   the catalog checks
//!
//! A fork of Azur EN Patch by kowa-lski (GNU AGPLv3) for the AP Mod Launcher; see NOTICE.
//!
//! and exposes the module `en_patch` (src/root.zig) to a launcher that depends on this
//! package and hosts the patch itself.
pub fn build(b: *Build) void {
    const optimize = b.standardOptimizeOption(.{});
    const target = b.standardTargetOptions(.{ .default_target = .{ .os_tag = .windows, .cpu_arch = .x86_64 } });

    // English display font; any file in assets/fonts.
    const font = b.option([]const u8, "font", "Font file in assets/fonts embedded for English text (default CrimsonPro.ttf)") orelse "CrimsonPro.ttf";
    const font_file = b.path(b.fmt("assets/fonts/{s}", .{font}));

    const library = b.addModule("en_patch", .{
        .root_source_file = b.path("src/root.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
    });
    addFontAndHooks(b, library, font_file);

    const proxy = b.addLibrary(.{
        .name = "ap-english",
        .linkage = .dynamic,
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/proxy-jp.zig"),
            .target = target,
            .optimize = optimize,
            .link_libc = true,
        }),
    });
    addFontAndHooks(b, proxy.root_module, font_file);
    // The DLL's options. A launcher passes its own to `install` instead.
    proxy.root_module.addAnonymousImport("config.zon", .{ .root_source_file = b.path("config.zon") });
    b.installArtifact(proxy);
    b.step("dll", "Build only ap-english.dll").dependOn(&b.addInstallArtifact(proxy, .{}).step);

    // The catalog checks run on the machine that builds, whatever the patch is built for.
    const catalog_tests = b.addTest(.{
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/english-jp.zig"),
            .target = b.graph.host,
            .optimize = optimize,
        }),
    });
    const checks = b.step("test", "Check the compiled translations and display settings");
    checks.dependOn(&b.addRunArtifact(catalog_tests).step);
    const display_tests = b.addTest(.{
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/display_options.zig"),
            .target = b.graph.host,
            .optimize = optimize,
        }),
    });
    checks.dependOn(&b.addRunArtifact(display_tests).step);
    const table_memory_tests = b.addTest(.{
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/jp_table_memory.zig"),
            .target = b.graph.host,
            .optimize = optimize,
        }),
    });
    checks.dependOn(&b.addRunArtifact(table_memory_tests).step);
    const line_break_tests = b.addTest(.{
        .root_module = b.createModule(.{
            .root_source_file = b.path("src/jp_line_breaks.zig"),
            .target = b.graph.host,
            .optimize = optimize,
        }),
    });
    checks.dependOn(&b.addRunArtifact(line_break_tests).step);
}

/// What the text hooks need beside their own sources: the embedded font and MinHook.
fn addFontAndHooks(b: *Build, module: *Build.Module, font_file: Build.LazyPath) void {
    module.addAnonymousImport("english-font", .{ .root_source_file = font_file });
    inline for (.{ "CrimsonPro", "Alegreya", "Lora", "Fraunces", "AlegreyaSans", "YsabeauOffice", "ProzaLibre", "SourceSans3", "Cabin" }) |name| {
        module.addAnonymousImport("english-font-" ++ name, .{ .root_source_file = b.path("assets/fonts/" ++ name ++ ".ttf") });
    }
    module.addCSourceFiles(.{
        .root = b.path("vendor/minhook/src"),
        .files = &.{ "buffer.c", "hook.c", "trampoline.c", "hde/hde64.c" },
        .flags = &.{"-fno-sanitize=undefined"},
    });
}

const Build = std.Build;
const std = @import("std");
