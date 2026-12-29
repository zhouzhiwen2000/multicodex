#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test -f dist/index.html
mkdir -p .build/packages
stage=$(mktemp -d /tmp/multicodex-deb.XXXXXXXX)
trap 'if [[ "$stage" == /tmp/multicodex-deb.???????? && -d "$stage" && ! -L "$stage" ]]; then rm -rf -- "$stage"; fi' EXIT
app="$stage/usr/lib/multicodex"
mkdir -p "$app/desktop" "$stage"/{DEBIAN,usr/bin,usr/share/applications,usr/share/icons/hicolor/1024x1024/apps}
chmod 755 "$stage" "$stage/DEBIAN"
install -Dm644 LICENSE "$stage/usr/share/doc/multicodex/copyright"
cp -r dist app.py server.py history.py runtime.py worker.py wire.py "$app/"
chmod -R u=rwX,go=rX "$app"
cp desktop/icon.png "$app/desktop/"
cp desktop/icon.png "$stage/usr/share/icons/hicolor/1024x1024/apps/multicodex.png"
# Keep GTK, WebKit and the Python interpreter in the distro's update cycle.
python3 -m pip install --no-compile --disable-pip-version-check --target "$app" "$(grep '^pywebview==' desktop/requirements.txt)"
cat > "$stage/DEBIAN/control" <<EOF
Package: multicodex
Version: 0.2.14
Architecture: all
Maintainer: MultiCodex <zhouzhiwen2000@users.noreply.github.com>
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, gir1.2-soup-3.0
Recommends: openssh-client, python3-pil
Description: MultiCodex desktop client for local and SSH Codex sessions
EOF
cat > "$stage/usr/bin/multicodex" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -EsB /usr/lib/multicodex/app.py "$@"
EOF
chmod 755 "$stage/usr/bin/multicodex"
cat > "$stage/usr/share/applications/multicodex.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=MultiCodex
Comment=Work with local and remote Codex sessions
Exec=/usr/bin/multicodex
Icon=multicodex
Categories=Development;
Terminal=false
EOF
dpkg-deb --root-owner-group --build "$stage" .build/packages/MultiCodex-linux.deb
