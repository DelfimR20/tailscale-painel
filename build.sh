#!/bin/bash
# Gera o pacote .deb a partir da pasta pkg/
set -e
cd "$(dirname "$0")"
VER=$(grep '^Version:' pkg/DEBIAN/control | cut -d' ' -f2)
find pkg -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
chmod 755 pkg/DEBIAN/postinst pkg/usr/bin/tailscale-painel pkg/usr/share/tailscale-painel/*
dpkg-deb --root-owner-group --build pkg "tailscale-painel_${VER}_all.deb"
echo "Gerado: tailscale-painel_${VER}_all.deb"
