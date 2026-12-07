#!/bin/bash
# Instala o Tailscale ou atualiza para a versao mais recente (repositorio oficial)
esperar_apt() {
  local n=0
  while fuser /var/lib/apt/lists/lock /var/lib/dpkg/lock /var/lib/dpkg/lock-frontend >/dev/null 2>&1; do
    [ $n -eq 0 ] && echo "   Aguardando outro apt terminar..."
    n=$((n+1)); [ $n -gt 300 ] && { echo "   apt ocupado ha 10 min, abortando"; return 1; }
    sleep 2
  done
}
APT="-o DPkg::Lock::Timeout=600"

# evita duas instalacoes ao mesmo tempo (postinst + botao do painel)
exec 9>/run/tailscale-painel-install.lock
flock -w 900 9 || { echo "Outra instalacao em andamento"; exit 1; }

instalar_oficial() {
  # Repositorio oficial do Ubuntu (Zorin usa a base Ubuntu: UBUNTU_CODENAME)
  . /etc/os-release
  COD="${UBUNTU_CODENAME:-$VERSION_CODENAME}"
  echo "   Base Ubuntu: $COD"
  mkdir -p --mode=0755 /usr/share/keyrings
  if curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${COD}.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg \
     && curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${COD}.tailscale-keyring.list" -o /etc/apt/sources.list.d/tailscale.list \
     && esperar_apt && { apt-get $APT update || echo "   (aviso: algum repositorio falhou no update, continuando)"; } \
     && esperar_apt && DEBIAN_FRONTEND=noninteractive apt-get $APT install -y tailscale; then
    return 0
  fi
  echo "   Repositorio falhou, tentando script oficial..."
  esperar_apt; curl -fsSL https://tailscale.com/install.sh | sh
}

if snap list tailscale >/dev/null 2>&1; then
  echo ">> Tailscale via Snap detectado (versao atrasada). Migrando para o pacote oficial..."
  SNAPSTATE=""
  for f in /var/snap/tailscale/common/tailscaled.state /var/snap/tailscale/current/tailscaled.state; do
    [ -f "$f" ] && SNAPSTATE="$f" && break
  done
  [ -n "$SNAPSTATE" ] && cp -a "$SNAPSTATE" /root/tailscaled.state.bak && echo "   Login salvo de $SNAPSTATE"
  snap stop tailscale 2>/dev/null
  snap remove --purge tailscale || exit 1
  hash -r
  instalar_oficial || exit 1
  if [ -n "$SNAPSTATE" ]; then
    systemctl stop tailscaled
    mkdir -p /var/lib/tailscale
    cp -a /root/tailscaled.state.bak /var/lib/tailscale/tailscaled.state
    echo "   Login restaurado (a maquina continua a mesma na rede)"
  fi
elif ! command -v tailscale >/dev/null 2>&1; then
  echo ">> Instalando Tailscale..."
  instalar_oficial || exit 1
else
  echo ">> Atualizando..."
  tailscale update --yes 2>&1 || {
    esperar_apt && { apt-get $APT update -qq || true; } && DEBIAN_FRONTEND=noninteractive apt-get $APT install -y --only-upgrade tailscale
  } || instalar_oficial
fi
systemctl enable tailscaled 2>/dev/null
systemctl restart tailscaled 2>/dev/null
sleep 3
# libera o usuario para controlar o Tailscale sem senha
OP="${TS_OPERATOR:-$SUDO_USER}"
if [ -n "$OP" ] && [ "$OP" != "root" ]; then
  for i in 1 2 3 4 5; do
    /usr/bin/tailscale set --operator="$OP" 2>/dev/null && { echo "Operator definido: $OP"; break; }
    sleep 2
  done
fi
echo "Versao atual: $(/usr/bin/tailscale version 2>/dev/null | head -1)"
/usr/bin/tailscale status 2>/dev/null | head -5
