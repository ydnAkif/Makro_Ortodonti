#!/usr/bin/env bash
#
# Gece yedekleme görevini macOS launchd'ye kurar.
#
# Kullanım:
#   bash scripts/install_backup_schedule.sh          # kur
#   bash scripts/install_backup_schedule.sh --uninstall   # kaldır
#
# Uygulama içi zamanlayıcı yalnızca süreç açıkken yedek alır; bu betik
# uygulama kapalı olsa bile her gece 02:15'te çalışan bir LaunchAgent kurar.
set -euo pipefail

LABEL="com.makroortodonti.backup"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEMPLATE="${SCRIPT_DIR}/backup_schedule/${LABEL}.plist"
AGENT_DIR="${HOME}/Library/LaunchAgents"
AGENT_PATH="${AGENT_DIR}/${LABEL}.plist"

if [[ "${1:-}" == "--uninstall" ]]; then
    launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || true
    rm -f "${AGENT_PATH}"
    echo "Kaldırıldı: ${LABEL}"
    exit 0
fi

if [[ ! -x "${PROJECT_DIR}/.venv/bin/python" ]]; then
    echo "Hata: ${PROJECT_DIR}/.venv/bin/python bulunamadı." >&2
    echo "Önce sanal ortamı kurun: uv venv .venv && uv pip install -r requirements-dev.txt" >&2
    exit 1
fi

mkdir -p "${AGENT_DIR}" "${PROJECT_DIR}/logs"

# Şablondaki __PROJECT_DIR__ yer tutucusunu gerçek yol ile değiştir.
sed "s|__PROJECT_DIR__|${PROJECT_DIR}|g" "${TEMPLATE}" > "${AGENT_PATH}"

# Eski yükleme varsa kaldır, sonra yeniden yükle.
launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "${AGENT_PATH}"
launchctl enable "gui/$(id -u)/${LABEL}"

echo "Kuruldu: ${AGENT_PATH}"
echo "Görev her gece 02:15'te çalışır. Günlükler: ${PROJECT_DIR}/logs/backup.log"
echo "Hemen denemek için: launchctl kickstart -k gui/$(id -u)/${LABEL}"
