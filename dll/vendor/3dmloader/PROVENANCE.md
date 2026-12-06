# 3dmloader.dll

Unmodified x64 loader from XXMI-Libs-Package **v1.3.3**, copied from the user's
tested XXMI-Launcher-AZMI installation (`Resources/Packages/XXMI/3dmloader.dll`).
Its SHA-256 was also checked against `3dmloader.dll` in the upstream v1.3.3 release ZIP.

- Upstream: https://github.com/SpectrumQT/XXMI-Libs-Package
- Release: https://github.com/SpectrumQT/XXMI-Libs-Package/releases/tag/v1.3.3
- Source commit: `8bd31f74727f033b3d9049509e19da3563c8b98c`
- Complete corresponding upstream source:
  https://github.com/SpectrumQT/XXMI-Libs-Package/archive/8bd31f74727f033b3d9049509e19da3563c8b98c.zip
- SHA-256: `9ceda59fe398659dc804189ccc5e55db64284de7515679a067061e2512bb74cd`
- Licence: GPLv3, included as `LICENSE.GPL.txt`; upstream notices in `COPYING.txt`
  and `AUTHORS.txt` are retained.

`Injector.cpp`, the empty `Injector.h` and `InjectorLib.vcxproj` are unmodified
from `InjectorLib/` at that commit. Build the project as Release/x64 with Visual
Studio 2022 and the Windows SDK (`v143`); its output name is `3dmloader.dll`.

The patch uses only `Inject(DWORD pid, LPCWSTR path, int timeout)` with the same
calling convention and arguments as XXMI Launcher's `DllInjector.inject_libraries`.
The standalone scripts are original code. They do not include the XXMI launcher,
its configuration, rendering DLLs, model importer, shader tools or user keys.
