#!/usr/bin/env bash
# Installs and maintains the Claude Quotas relay with Docker Compose. Can be run again at any time:
# it completes what is missing and never replaces a certificate, a token or a sign-in by itself.
# It only touches the Compose project "claude-quotas", never the relay of Codex Quotas.
set -euo pipefail

readonly CALLER=$PWD
cd "$(dirname "${BASH_SOURCE[0]}")/relay"
umask 077

readonly IMAGE=claude-quotas-relay
readonly PROJECT=${COMPOSE_PROJECT_NAME:-claude-quotas} # another name for the tests only
readonly VOLUME=${PROJECT}_data
readonly CONFIG=/data/.config/claude-quotas
readonly SETUP=devboard-setup
readonly CODEX_PORT=8765

ADDRESS="" NAME="" PORT="" YES="" LOGIN=yes DEMO=""

# --- Messages -----------------------------------------------------------------------------------

case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in fr*) FRENCH=yes ;; *) FRENCH="" ;; esac

t() { if [ -n "$FRENCH" ]; then printf '%s' "$2"; else printf '%s' "$1"; fi; }
say() { printf '%s\n' "$(t "$1" "$2")"; }
step() { printf '\n== %s\n' "$(t "$1" "$2")"; }
fail() { printf '\n%s\n' "$(t "$1" "$2")" >&2; exit 1; }

interactive() { [ -z "$YES" ] && [ -t 0 ]; }

confirm() {
    [ -n "$YES" ] && return 0
    [ -t 0 ] || fail "Nothing was changed. Add --yes to confirm without a terminal." \
        "Rien n'a été modifié. Ajoute --yes pour confirmer sans terminal."
    local answer
    read -r -p "$(t "$1 [y/N] " "$2 [o/N] ")" answer
    case "$answer" in y | Y | yes | o | O | oui) return 0 ;; esac
    fail "Nothing was changed." "Rien n'a été modifié."
}

usage() {
    if [ -n "$FRENCH" ]; then
        cat <<'TEXT'
Utilisation : ./install.sh [commande] [options]

  install              installe le relais, ou termine une installation interrompue (par défaut)
  status               état du relais, du certificat et du compte Claude, puis diagnostic complet
  update               reconstruit et redémarre, après une sauvegarde ; revient en arrière en cas d'échec
  rollback             revient à l'image d'avant la dernière mise à jour
  backup               sauvegarde les réglages, le certificat et le jeton (pas la connexion Claude)
  restore FICHIER      restaure une sauvegarde
  renew [--token-only | --undo]
                       remplace le certificat et le jeton, ou reprend les précédents ;
                       avec --address ou --name pour changer l'adresse de la Devboard
  account [status | login | switch | logout]
                       compte Claude utilisé par le relais
  export               recrée relay/devboard-setup, à copier sur le PC qui configure la Devboard

Options de install (et de renew pour les deux premières) :
  --address IP         adresse IPv4 de ce serveur sur ton réseau
  --name NOM           nom DNS que la Devboard utilisera à la place de l'adresse
  --port PORT          port du relais (8766 par défaut)
  --no-login           ne pas connecter le compte Claude maintenant
  --demo               valeurs fictives, sans compte Claude
  --yes                ne rien demander
TEXT
    else
        cat <<'TEXT'
Usage: ./install.sh [command] [options]

  install              install the relay, or finish an interrupted installation (default)
  status               state of the relay, certificate and Claude account, then a full check
  update               rebuild and restart after a backup; go back by itself if it fails
  rollback             go back to the image used before the last update
  backup               save the settings, certificate and token (not the Claude sign-in)
  restore FILE         restore a backup
  renew [--token-only | --undo]
                       replace the certificate and token, or take the previous ones back;
                       with --address or --name to change what the Devboard uses
  account [status | login | switch | logout]
                       Claude account used by the relay
  export               write relay/devboard-setup again, for the computer that sets up the Devboard

Options of install (and of renew for the first two):
  --address IP         IPv4 address of this server on your network
  --name NAME          DNS name the Devboard will use instead of the address
  --port PORT          port of the relay (default 8766)
  --no-login           do not sign in to Claude now
  --demo               sample values, without a Claude account
  --yes                do not ask anything
TEXT
    fi
}

# --- Docker -------------------------------------------------------------------------------------

compose() { docker compose --ansi never "$@"; }

# Runs a command of the relay image with its volume. Needs no running relay.
in_relay() {
    local entrypoint=$1
    shift
    COMPOSE_PROGRESS=quiet compose run --rm --no-deps -T --entrypoint "$entrypoint" relay "$@" </dev/null
}

relay() { in_relay python3 /app/relay.py "$@"; }

# Same thing in this terminal, for the commands that ask questions.
relay_here() { compose run --rm --no-deps relay "$@"; }

container() {
    docker ps -aq --filter "label=com.docker.compose.project=$PROJECT" \
        --filter label=com.docker.compose.service=relay \
        --filter label=com.docker.compose.oneoff=False | sed -n 1p
}

# The container comes from this version of the project, not from an older one.
is_current() { [ "$(docker inspect -f '{{.Config.Image}}' "$(container)" 2>/dev/null)" = "$IMAGE:$(image_tag)" ]; }

running() { [ "$(docker inspect -f '{{.State.Running}}' "$(container)" 2>/dev/null)" = true ]; }

check_dependencies() {
    command -v docker >/dev/null || fail \
        "Docker is missing. See https://docs.docker.com/engine/install/" \
        "Docker est absent. Voir https://docs.docker.com/engine/install/"
    docker compose version >/dev/null 2>&1 || fail \
        "The Docker Compose plugin is missing. See https://docs.docker.com/compose/install/linux/" \
        "Le plugin Docker Compose est absent. Voir https://docs.docker.com/compose/install/linux/"
    docker info >/dev/null 2>&1 || fail \
        "Docker does not answer. Start it, or run this script with a user allowed to use it (sudo)." \
        "Docker ne répond pas. Démarre-le, ou lance ce script avec un utilisateur autorisé (sudo)."
}

# --- Settings -----------------------------------------------------------------------------------

setting() { [ -f .env ] && sed -n "s/^$1=//p" .env | tail -n 1 | tr -d "\"'\r" || true; }

# Changes one line of .env and keeps the others. An empty value removes the line.
save_setting() {
    local temporary
    temporary=$(mktemp .env.XXXXXX)
    if [ -f .env ]; then grep -v "^$1=" .env >"$temporary" || true; fi
    if [ -n "$2" ]; then printf '%s=%s\n' "$1" "$2" >>"$temporary"; fi
    mv "$temporary" .env
}

port() { local value; value=$(setting RELAY_PORT); printf '%s' "${value:-8766}"; }

# Address or name used by the Devboard: the chosen one, or the first one in the certificate.
devboard_host() {
    local host
    host=$(setting RELAY_HOST)
    [ -n "$host" ] || host=$(certificate_names | sed -n 1p)
    printf '%s' "${host:-$(setting RELAY_BIND)}"
}

# The chosen name, and the address in every case: either one can then be used.
certificate_options() {
    printf '%s\n%s\n' --host "$(setting RELAY_BIND)"
    if [ -n "$(setting RELAY_HOST)" ] && [ "$(setting RELAY_HOST)" != "$(setting RELAY_BIND)" ]; then
        printf '%s\n%s\n' --host "$(setting RELAY_HOST)"
    fi
}

relay_url() { printf 'https://%s:%s/v1/quotas' "$(devboard_host)" "$(port)"; }

has_volume() { docker volume inspect "$VOLUME" >/dev/null 2>&1; }
image_tag() { compose config --images | sed -n "s/^$IMAGE://p" | sed -n 1p; }
has_certificate() { in_relay test -f "$CONFIG/server.crt" 2>/dev/null; }
certificate_names() {
    in_relay openssl x509 -in "$CONFIG/server.crt" -noout -ext subjectAltName 2>/dev/null |
        grep -oE '(DNS|IP Address):[^, ]+' | sed -E 's/^(DNS|IP Address)://' | awk '!seen[$0]++'
}

need_installation() {
    if [ ! -f .env ] || ! has_volume; then
        fail "There is no relay installed from this folder. Run ./install.sh first." \
            "Aucun relais n'est installé depuis ce dossier. Lance d'abord ./install.sh."
    fi
}

# A new copy of the project next to a running relay, for example version 1.0: take its address over.
adopt_running_relay() {
    [ -f .env ] && return 0
    local id address published
    id=$(container)
    [ -n "$id" ] || return 0
    address=$(docker inspect -f '{{with index .HostConfig.PortBindings "8766/tcp"}}{{(index . 0).HostIp}}{{end}}' "$id")
    published=$(docker inspect -f '{{with index .HostConfig.PortBindings "8766/tcp"}}{{(index . 0).HostPort}}{{end}}' "$id")
    valid_address "$address" || return 0
    say "The running relay was installed from another folder. Its address, $address:$published, is kept." \
        "Le relais actuel vient d'un autre dossier. Son adresse, $address:$published, est conservée."
    save_setting RELAY_BIND "$address"
    if [ "$published" != 8766 ]; then save_setting RELAY_PORT "$published"; fi
}

# --- Network ------------------------------------------------------------------------------------

valid_address() {
    local part
    [[ $1 =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
    for part in "${BASH_REMATCH[@]:1}"; do [ "$((10#$part))" -le 255 ] || return 1; done
}

all_addresses() {
    if command -v ip >/dev/null; then
        ip -4 -o addr | awk '{ sub("/.*", "", $4); print $4 }'
    else
        { hostname -I | tr ' ' '\n'; echo 127.0.0.1; } 2>/dev/null
    fi
}

# Addresses worth proposing, without the loopback and the internal networks of Docker.
addresses() {
    if command -v ip >/dev/null; then
        ip -4 -o addr show scope global |
            awk '$2 !~ /^(docker|br-|veth|virbr|cni|flannel)/ { sub("/.*", "", $4); print $4 }'
    else
        # Docker gives 172.17 to 172.31 to its own networks.
        hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9]+(\.[0-9]+){3}$' |
            grep -vE '^172\.(1[7-9]|2[0-9]|3[01])\.' || true
    fi
}

port_in_use() {
    # Something may listen on every address: the connection tells it too.
    (exec 3<>"/dev/tcp/$1/$2") 2>/dev/null ||
        { command -v ss >/dev/null && ss -Hltn "sport = :$2" | grep -E "(^|[[:space:]])($1|0\.0\.0\.0|\*|\[::\]):$2[[:space:]]" >/dev/null; }
}

check_port() {
    [[ $2 =~ ^[0-9]{1,5}$ ]] && [ "$2" -ge 1024 ] && [ "$2" -le 65535 ] || {
        say "Choose a port from 1024 to 65535." "Choisis un port de 1024 à 65535."
        return 1
    }
    if [ "$2" = "$CODEX_PORT" ]; then
        say "Port $CODEX_PORT belongs to Codex Quotas." "Le port $CODEX_PORT est celui de Codex Quotas."
        return 1
    fi
    if port_in_use "$1" "$2"; then
        say "Port $2 is already used on $1." "Le port $2 est déjà utilisé sur $1."
        return 1
    fi
}

choose_address() {
    local list=() choice
    mapfile -t list < <(addresses)
    if [ -z "$ADDRESS" ]; then
        if ! interactive; then
            [ "${#list[@]}" -eq 1 ] || fail "Give the address of this server with --address." \
                "Donne l'adresse de ce serveur avec --address."
            ADDRESS=${list[0]}
        else
            say "Addresses of this server:" "Adresses de ce serveur :"
            local index
            for index in "${!list[@]}"; do printf '  %d) %s\n' "$((index + 1))" "${list[$index]}"; done
            read -r -p "$(t "Address on your network, number or IP [1]: " "Adresse sur ton réseau, numéro ou IP [1] : ")" choice
            choice=${choice:-1}
            if [[ $choice =~ ^[0-9]{1,2}$ ]] && [ "$choice" -ge 1 ] && [ "$choice" -le "${#list[@]}" ]; then
                ADDRESS=${list[$((choice - 1))]}
            else
                ADDRESS=$choice
            fi
        fi
    fi
    valid_address "$ADDRESS" || fail "This is not an IPv4 address: $ADDRESS" "Ce n'est pas une adresse IPv4 : $ADDRESS"
    all_addresses | grep -xF "$ADDRESS" >/dev/null || fail \
        "$ADDRESS is not an address of this server." "$ADDRESS n'est pas une adresse de ce serveur."
}

choose_port() {
    PORT=${PORT:-8766}
    until check_port "$ADDRESS" "$PORT"; do
        interactive || fail "Choose another port with --port." "Choisis un autre port avec --port."
        read -r -p "$(t "Another port: " "Autre port : ")" PORT
    done
}

choose_name() {
    if [ -z "$NAME" ] && interactive; then
        say "The Devboard can use the address $ADDRESS directly (recommended: give it a fixed lease in your router)." \
            "La Devboard peut utiliser directement l'adresse $ADDRESS (recommandé : réserve-la dans ton routeur)."
        read -r -p "$(t "DNS name of this server, or Enter to use the address: " "Nom DNS de ce serveur, ou Entrée pour utiliser l'adresse : ")" NAME
    fi
    if [ -n "$NAME" ]; then check_name; fi
}

check_name() {
    local address=${ADDRESS:-$(setting RELAY_BIND)}
    [[ $NAME =~ ^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$ ]] || fail \
        "This is not a DNS name: $NAME" "Ce n'est pas un nom DNS : $NAME"
    case "$NAME" in
    *.local) say "Warning: a .local name often fails on the Devboard. Prefer the address or a name of your DNS server." \
        "Attention : un nom en .local échoue souvent sur la Devboard. Préfère l'adresse ou un nom de ton serveur DNS." ;;
    esac
    if ! getent ahostsv4 "$NAME" | awk '{ print $1 }' | grep -xF "$address" >/dev/null; then
        say "Warning: $NAME does not lead to $address from this server. Add it to your DNS server: a line in /etc/hosts is not enough for the Devboard." \
            "Attention : $NAME ne mène pas à $address depuis ce serveur. Ajoute-le à ton serveur DNS : une ligne dans /etc/hosts ne suffit pas pour la Devboard."
    fi
}

# --- Steps --------------------------------------------------------------------------------------

start() {
    compose up -d --no-build --remove-orphans=false
    local attempt
    for attempt in $(seq 30); do
        # Works with every version of the image.
        if compose exec -T relay python3 -c \
            'import socket; socket.create_connection(("127.0.0.1", 8766), 2).close()' >/dev/null 2>&1; then
            return 0
        fi
        [ "$attempt" -lt 30 ] && sleep 1
    done
    say "The relay does not start. Its log:" "Le relais ne démarre pas. Son journal :"
    compose logs --no-log-prefix --tail 15 relay
    return 1
}

diagnose() {
    step "Full check, the way the Devboard connects" "Diagnostic complet, comme la Devboard"
    relay doctor --url "$(relay_url)" --ca "$CONFIG/ca.crt" --token-file "$CONFIG/token"
}

export_setup() {
    mkdir -p "$SETUP"
    chmod 700 "$SETUP"
    local file
    for file in ca.crt token; do
        in_relay cat "$CONFIG/$file" >"$SETUP/$file.new"
        [ -s "$SETUP/$file.new" ] || fail "$file could not be read" "$file est illisible"
        mv "$SETUP/$file.new" "$SETUP/$file"
    done
    relay_url >"$SETUP/relay.url"
    say "Files for the Devboard: $PWD/$SETUP (keep them private, the token is inside)" \
        "Fichiers pour la Devboard : $PWD/$SETUP (à garder privés, le jeton est dedans)"
}

next_steps() {
    step "Now on the computer with the Devboard" "Maintenant, sur le PC où tu branches la Devboard"
    say "Copy the folder $SETUP into the relay folder of the project, then:" \
        "Copie le dossier $SETUP dans le dossier relay du projet, puis :"
    printf '  python relay.py doctor --setup %s\n  python relay.py provision --setup %s\n' "$SETUP" "$SETUP"
    say "Delete the folder when the Devboard works." "Supprime le dossier quand la Devboard fonctionne."
}

backup() {
    local work file
    has_certificate || fail "There is no certificate to save yet." "Il n'y a pas encore de certificat à sauvegarder."
    mkdir -p backups
    chmod 700 backups
    work=$(mktemp -d backups/.work.XXXXXX)
    in_relay tar -C "$CONFIG" -cf - ca.crt server.crt server.key token >"$work/config.tar"
    cp .env "$work/relay.env"
    file="backups/claude-quotas-$(date +%Y%m%d-%H%M%S).tar.gz"
    [ ! -e "$file" ] || file="${file%.tar.gz}-$$.tar.gz"
    tar -C "$work" -czf "$file" config.tar relay.env
    rm -r "$work"
    say "Backup: $PWD/$file (private: it contains the key and the token)" \
        "Sauvegarde : $PWD/$file (privée : elle contient la clé et le jeton)"
}

# --- Commands -----------------------------------------------------------------------------------

install() {
    check_dependencies
    adopt_running_relay
    if [ -f .env ] && has_volume && [ -n "$(container)" ] && is_current && has_certificate; then
        say "The relay is already installed. Nothing was changed." "Le relais est déjà installé. Rien n'a été modifié."
        say "See ./install.sh status, update, renew or account." "Voir ./install.sh status, update, renew ou account."
        return 0
    fi
    if [ -n "$(container)" ]; then
        # For example version 1.0, whose image has another tag.
        fail "Another version of the relay is installed. Use ./install.sh update: it keeps the settings." \
            "Une autre version du relais est installée. Utilise ./install.sh update : elle garde les réglages."
    fi

    if [ ! -f .env ]; then
        step "Address of the relay" "Adresse du relais"
        choose_address
        choose_port
        choose_name
        printf '\n'
        say "Relay on $ADDRESS:$PORT, used by the Devboard as ${NAME:-$ADDRESS}." \
            "Relais sur $ADDRESS:$PORT, utilisé par la Devboard avec ${NAME:-$ADDRESS}."
        if has_volume; then
            say "The Docker volume $VOLUME already exists: its certificate and sign-in are kept." \
                "Le volume Docker $VOLUME existe déjà : son certificat et sa connexion sont conservés."
        fi
        confirm "Install?" "Installer ?"
        save_setting RELAY_BIND "$ADDRESS"
        save_setting RELAY_HOST "${NAME:-$ADDRESS}"
        if [ "$PORT" != 8766 ]; then save_setting RELAY_PORT "$PORT"; fi
        if [ -n "$DEMO" ]; then save_setting RELAY_EXTRA --demo; fi
    else
        say "Finishing with the settings of $PWD/.env" "Suite de l'installation avec les réglages de $PWD/.env"
    fi

    step "Image" "Image"
    compose build
    step "Certificate and token" "Certificat et jeton"
    if has_certificate; then
        say "Kept: they already exist." "Conservés : ils existent déjà."
    else
        local hosts=()
        mapfile -t hosts < <(certificate_options)
        relay init "${hosts[@]}"
    fi

    if [ "$(setting RELAY_EXTRA)" != --demo ]; then
        step "Claude account" "Compte Claude"
        if relay account status; then
            :
        elif [ -z "$LOGIN" ] || ! interactive; then
            say "Sign in later with: ./install.sh account login" "Connecte-toi plus tard avec : ./install.sh account login"
        else
            say "Open the address below in a browser, then paste the code here." \
                "Ouvre l'adresse ci-dessous dans un navigateur, puis colle le code ici."
            relay_here account login || say "Try again later: ./install.sh account login" \
                "À refaire plus tard : ./install.sh account login"
        fi
    fi

    step "Start" "Démarrage"
    start || exit 1
    local result=0
    diagnose || result=$?
    step "Files for the Devboard" "Fichiers pour la Devboard"
    export_setup
    next_steps
    # Without a sign-in, the check is expected to fail at the last step.
    if [ -z "$LOGIN" ]; then return 0; fi
    return "$result"
}

status() {
    check_dependencies
    need_installation
    step "Relay" "Relais"
    compose ps --format 'table {{.Service}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'
    printf 'Claude Code: %s\n' "$(in_relay claude --version 2>/dev/null || t unknown inconnu)"
    step "Certificate" "Certificat"
    certificate_names | paste -sd ' ' -
    in_relay openssl x509 -in "$CONFIG/server.crt" -noout -enddate
    if [ "$(setting RELAY_EXTRA)" != --demo ]; then
        step "Claude account" "Compte Claude"
        relay account status || say "On this server: ./install.sh account login" \
            "Sur ce serveur : ./install.sh account login"
    fi
    diagnose
}

update() {
    check_dependencies
    adopt_running_relay
    need_installation
    local id
    id=$(container)
    [ -n "$id" ] || fail "No relay to update. Run ./install.sh." "Aucun relais à mettre à jour. Lance ./install.sh."
    say "The image is rebuilt from this folder and the relay restarts. Certificate, token and sign-in are kept." \
        "L'image est reconstruite depuis ce dossier et le relais redémarre. Certificat, jeton et connexion sont conservés."
    confirm "Update?" "Mettre à jour ?"
    docker tag "$(docker inspect -f '{{.Image}}' "$id")" "$IMAGE:previous"
    save_setting RELAY_TAG ""
    step "Image" "Image"
    compose build --pull
    step "Backup" "Sauvegarde"
    backup
    step "Start" "Démarrage"
    if ! start; then
        say "Going back to the previous image." "Retour à l'image précédente."
        save_setting RELAY_TAG previous
        start
        exit 1
    fi
    diagnose
}

rollback() {
    check_dependencies
    need_installation
    docker image inspect "$IMAGE:previous" >/dev/null 2>&1 || fail \
        "There is no previous image." "Il n'y a pas d'image précédente."
    confirm "Go back to the image used before the last update?" "Revenir à l'image d'avant la dernière mise à jour ?"
    save_setting RELAY_TAG previous
    start || exit 1
    say "Previous version running. ./install.sh update installs the new one again." \
        "Version précédente en marche. ./install.sh update réinstalle la nouvelle."
}

restore() {
    local file=${1:-} work names
    check_dependencies
    need_installation
    case "$file" in "" | /*) ;; *) [ -f "$file" ] || file="$CALLER/$file" ;; esac
    [ -f "$file" ] || fail "Give the backup file. They are in $PWD/backups." \
        "Donne le fichier de sauvegarde. Ils sont dans $PWD/backups."
    names=$(tar -tzf "$file" 2>/dev/null | sort | paste -sd ' ' -) || true
    [ "$names" = "config.tar relay.env" ] || fail "This is not a backup of this relay." "Ce n'est pas une sauvegarde de ce relais."
    confirm "Replace the settings, certificate and token with this backup?" \
        "Remplacer les réglages, le certificat et le jeton par cette sauvegarde ?"
    # What is replaced can be found again.
    if has_certificate; then backup; fi
    work=$(mktemp -d backups/.work.XXXXXX)
    tar -C "$work" -xzf "$file" config.tar relay.env
    names=$(tar -tf "$work/config.tar" | sort | paste -sd ' ' -)
    if [ "$names" != "ca.crt server.crt server.key token" ]; then
        rm -r "$work"
        fail "This backup is damaged. Nothing was changed." "Cette sauvegarde est abîmée. Rien n'a été modifié."
    fi
    compose run --rm --no-deps -T --entrypoint sh relay -ec "
        umask 077
        rm -rf $CONFIG.new && mkdir -p $CONFIG.new && tar -C $CONFIG.new -xf - && test -s $CONFIG.new/server.key
        rm -rf $CONFIG.previous && if [ -d $CONFIG ]; then mv $CONFIG $CONFIG.previous; fi
        mv $CONFIG.new $CONFIG" <"$work/config.tar"
    cp "$work/relay.env" .env
    rm -r "$work"
    compose up -d --no-build --force-recreate
    start || exit 1
    export_setup
    diagnose
}

renew() {
    check_dependencies
    need_installation
    local options=(--yes) undo=""
    case "${1:-}" in
    "") ;;
    --token-only) options+=(--token-only) ;;
    --undo) options+=(--undo) undo=yes ;;
    *) usage >&2; exit 2 ;;
    esac
    if [ -n "${1:-}" ] && [ -n "$ADDRESS$NAME" ]; then usage >&2; exit 2; fi
    if [ -n "$undo" ]; then
        confirm "Take the previous certificate and token back?" "Reprendre le certificat et le jeton précédents ?"
    else
        if [ -n "$ADDRESS" ]; then choose_address; fi
        if [ -n "$NAME" ]; then check_name; fi
        confirm "Replace them? Each Devboard stops until it is set up again over USB." \
            "Les remplacer ? Chaque Devboard s'arrête jusqu'à sa nouvelle configuration en USB."
        if [ -n "$ADDRESS" ]; then save_setting RELAY_BIND "$ADDRESS"; fi
        if [ -n "$NAME$ADDRESS" ]; then save_setting RELAY_HOST "${NAME:-$ADDRESS}"; fi
        # Without a chosen name, the certificate keeps the ones it has.
        if [ -n "$(setting RELAY_HOST)" ]; then
            mapfile -t -O "${#options[@]}" options < <(certificate_options)
        fi
    fi
    relay renew "${options[@]}"
    if [ -n "$undo" ] && ! certificate_names | grep -xF "$(devboard_host)" >/dev/null; then
        save_setting RELAY_HOST ""
    fi
    start || exit 1
    compose restart relay
    start || exit 1
    export_setup
    diagnose || true
    next_steps
}

account() {
    check_dependencies
    need_installation
    local action=${1:-status}
    case "$action" in
    status)
        relay account status || {
            say "On this server: ./install.sh account login" "Sur ce serveur : ./install.sh account login"
            return 1
        }
        return
        ;;
    login | switch | logout) ;;
    *) usage >&2; exit 2 ;;
    esac
    relay_here account "$action" ${YES:+--yes}
    # The relay would keep showing the readings of the previous account for a while.
    if running; then compose restart relay; fi
}

# --- Command line -------------------------------------------------------------------------------

COMMAND=install
case "${1:-}" in
install | status | update | rollback | backup | restore | renew | account | export) COMMAND=$1; shift ;;
esac
ARGUMENTS=()
while [ $# -gt 0 ]; do
    case "$1" in
    --address | --name | --port)
        [ $# -ge 2 ] || { usage >&2; exit 2; }
        case "$1" in --address) ADDRESS=$2 ;; --name) NAME=$2 ;; --port) PORT=$2 ;; esac
        shift
        ;;
    --no-login) LOGIN="" ;;
    --demo) DEMO=yes ;;
    --yes | -y) YES=yes ;;
    --help | -h) usage; exit 0 ;;
    --token-only | --undo) ARGUMENTS+=("$1") ;;
    -*) usage >&2; exit 2 ;;
    *) ARGUMENTS+=("$1") ;;
    esac
    shift
done

case "$COMMAND" in
backup) check_dependencies; need_installation; backup ;;
export) check_dependencies; need_installation; export_setup; next_steps ;;
*) "$COMMAND" ${ARGUMENTS[@]+"${ARGUMENTS[@]}"} ;;
esac
