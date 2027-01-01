# ffmpeg notice

Moment Capture Machine bundles a static Windows build of ffmpeg
(the "essentials" build from https://www.gyan.dev/ffmpeg/builds/),
downloaded during the GitHub Actions build and packed inside the .exe.

ffmpeg is free software. The essentials build includes libx264 and is
distributed under the GNU General Public License v3. The full license
text shipped with the ffmpeg build (`LICENSE.txt` from the build zip)
is attached to every GitHub Release of this project as
`FFMPEG-LICENSE.txt`, alongside the .exe.

- ffmpeg project: https://ffmpeg.org/
- Windows builds: https://www.gyan.dev/ffmpeg/builds/
- GPL v3: https://www.gnu.org/licenses/gpl-3.0.html

The Moment Capture Machine's own code (this repository) is Chris's;
the ffmpeg binary remains under its own license above.
