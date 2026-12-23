# Supplemental Windows notices

The collector copies notices present in the installed wheels. The files here supplement those notices for the specified upstream versions. When updating a dependency or the Python build, compare the collected notices and replace the matching supplements as needed.

| Build input | Upstream notice files |
| --- | --- |
| SEP 1.4.1 | [SEP license directory](https://github.com/sep-developers/sep/tree/v1.4.1/licenses) |
| Seiza 0.48.2 | [Apache-2.0 license](https://github.com/theatrus/seiza/blob/v0.48.2/LICENSE) |
| Qt for Python 6.12.0 and the software renderer | [LGPL-3.0-only license](https://github.com/pyside/pyside-setup/blob/v6.12.0/LICENSES/LGPL-3.0-only.txt), [Mesa 11.2.2 source archive](https://archive.mesa3d.org/older-versions/11.x/11.2.2/), [LLVM 3.6.2](https://releases.llvm.org/3.6.2/LICENSE.TXT) |
| rawpy 0.28.0 (`raw_r.dll`) | [LibRaw 0.22.2](https://github.com/LibRaw/LibRaw/tree/b93f6e45c194f5df9b02a43b1af9a54b4f41f33f) copyright file and the BSD headers of its DCB, FBDD and X3F sources. The wheel's [build script](https://github.com/letmaik/rawpy/blob/v0.28.0/.github/scripts/build-windows.ps1) links static libraries from [vcpkg 2026.07.29](https://github.com/microsoft/vcpkg/tree/2026.07.29/ports): [zlib 1.3.2](https://github.com/madler/zlib/blob/v1.3.2/LICENSE), [libjpeg-turbo 3.2.0](https://github.com/libjpeg-turbo/libjpeg-turbo/blob/3.2.0/LICENSE.md), [JasPer 4.2.9](https://github.com/jasper-software/jasper/blob/version-4.2.9/LICENSE.txt) and [Little CMS 2.19.1](https://github.com/mm2/Little-CMS/blob/lcms2.19.1/LICENSE) |
| CPython 3.13.18 release build | [OpenSSL 3.5.9](https://github.com/openssl/openssl/blob/openssl-3.5.9/LICENSE.txt), [Tcl 8.6.15](https://github.com/tcltk/tcl/blob/core-8-6-15/license.terms), [Expat 2.9.0](https://github.com/libexpat/libexpat/blob/R_2_9_0/expat/COPYING), [zlib 1.4](https://github.com/madler/zlib/blob/v1.4/LICENSE), [Python Build Standalone 20261110 notices for libffi, liblzma and mpdecimal](https://github.com/astral-sh/python-build-standalone/tree/20261110) |

The CPython supplements match the versions reported by the standalone Windows build used for release preparation. The collector also copies the Python license from the actual build environment and the Tk notice if supplied there.

The [International Color Consortium sRGB2014 profile](../../src/astromosaic/io/sRGB2014.icc) ships unchanged in both runtimes and in photo TIFFs. Its copyright is embedded in the profile. The registry's general profile terms allow copying, distribution and embedding. [ICC profile terms](https://registry.color.org/profile-library/#license) · [Download and provenance](https://registry.color.org/rgb-registry/srgbprofiles#v2)
