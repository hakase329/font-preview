#!/bin/bash
# フォントプレビューを常駐させ、nginxの /fonts/ で開けるようにする(何度実行してもよい)
# 使い方: sudo bash setup.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "sudo を付けて実行してください"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
CONF="${CONF:-/etc/nginx/sites-available/pi5-www}"

install -m 644 "$HERE/font-preview.service" /etc/systemd/system/font-preview.service
systemctl daemon-reload
systemctl enable font-preview
systemctl restart font-preview

install -m 644 "$HERE/font-preview.nginx.conf" /etc/nginx/snippets/font-preview.conf
if ! grep -q 'snippets/font-preview.conf' "$CONF"; then
    BACKUP="$CONF.bak-$(date +%Y%m%d-%H%M%S)"
    cp -p "$CONF" "$BACKUP"
    # server ブロックの最後の } の直前に include を1行足す
    LAST="$(grep -n '^}' "$CONF" | tail -1 | cut -d: -f1)"
    sed -i "${LAST}i\\
\\
    # フォントプレビュー (~/workspace/font-preview)\\
    include snippets/font-preview.conf;" "$CONF"
    if ! nginx -t; then
        cp -p "$BACKUP" "$CONF"
        echo "設定エラーのため元に戻しました"; exit 1
    fi
    echo "nginx設定に追記しました (バックアップ: $BACKUP)"
fi
nginx -t
systemctl reload nginx
curl -fsS --retry 10 --retry-all-errors --retry-delay 1 -o /dev/null http://127.0.0.1/fonts/ && echo "完了: /fonts/ で開けます"
