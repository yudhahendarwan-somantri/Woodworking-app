#!/bin/bash
# Klik dua kali di Mac untuk menjalankan Woodcraft Studio.
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

if ! command -v uv >/dev/null; then
  echo "Woodcraft Studio memerlukan uv, pemasang Python dari astral.sh."
  read -r -p "Pasang uv sekarang? (y/t) " jawab
  [[ "$jawab" == [yY]* ]] || exit 0
  curl -LsSf https://astral.sh/uv/install.sh | sh || { read -r -p "Pemasangan uv gagal. Tekan Enter untuk menutup."; exit 1; }
fi

echo "Membuka Woodcraft Studio. Biarkan jendela ini terbuka selama aplikasi dipakai."
uv run --frozen woodcraft "$@" || read -r -p "Aplikasi berhenti karena galat. Tekan Enter untuk menutup."
