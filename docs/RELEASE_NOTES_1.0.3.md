## AP Mod Launcher 1.0.3

On 0.9.22 or newer, press **Update** in the banner at the top of the launcher. On 0.9.21
or older, download `AP-Mod-Launcher-1.0.3.zip` and drag your launcher folder onto
`Update existing install.bat` in it.

- **Much faster builds when two edits share game files**: two outfits of the same
  character (for example two player outfits) change some of the same game files. Until
  now, that made the launcher build **every** selected edit a second time, all together,
  on every change, which with many edits took over an hour. Now only the edits that share
  files are built together, and that result is cached like every other edit: changing one
  edit rebuilds only that edit, and starting again with nothing changed is instant.

Your existing build cache stays valid: edits built with 1.0.2 are reused.

All changes of 1.0.2, 1.0.1 and 1.0.0 remain included.
