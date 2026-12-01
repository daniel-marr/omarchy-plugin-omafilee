# Credits and third-party notices

## Filee

OmaFilee is an unofficial Omarchy front end for
[Filee](https://github.com/KnifeLemon/Filee) by Myeonggu Kim (KnifeLemon) and
the Filee contributors. It is not made, endorsed or supported by the Filee
project. Please report OmaFilee problems here, not to Filee.

All conversion is done by Filee's command line. OmaFilee downloads a build of
it, the converter, when you click **Set up**. That build is made by this
repository ([`engine/build.sh`](engine/build.sh)) from Filee's unmodified source
at the commit pinned in [`engine/filee.lock.json`](engine/filee.lock.json),
without Filee's desktop app. It is distributed under Filee's MIT licence, which
is included in the archive as `FILEE-LICENSE.txt`.

The converter archive also contains, unmodified:

- the .NET runtime and the libraries Filee's command line depends on, each
  under its own licence, listed in Filee's `THIRD-PARTY-NOTICES.md`, which is
  included in the archive;
- [7-Zip](https://github.com/ip7z/7zip) and
  [rhwp](https://github.com/edwardkim/rhwp), the two helper programs Filee
  bundles, with their licence files, in `engines/`.

`catalog.json` in the archive is written at build time by
[`engine/catalog`](engine/catalog) from Filee's own classes and English
translation file: format and preset names, Filee's default donuts and its
conversion routes are Filee's.

The donut itself (dropping files on the middle, presets fanned out around it,
a second face for less common conversions) is Filee's design, re-implemented
here in QML. Filee's licence:

```
MIT License

Copyright (c) 2026 Myeonggu Kim (KnifeLemon) and Filee contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Omarchy

Built on the Omarchy shell's plugin API and UI components (`qs.Commons`,
`qs.Ui`), which the shell provides at runtime; nothing from Omarchy is bundled.
