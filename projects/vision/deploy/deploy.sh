#!/usr/bin/env bash
# Run as the dedicated deployment user, from a trusted offline bundle.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
name=vision-gateway
state="$HOME/.local/state/vision"
mkdir -p "$state"
exec 9>"$state/lock"
flock -n 9 || { echo "Deployment already in progress" >&2; exit 1; }
test "$(id -u)" != 0
docker info --format '{{json .SecurityOptions}}' | grep -q '"name=rootless"' || {
    echo "Use rootless Docker" >&2; exit 1;
}
check() {
    docker exec -i "$1" python -B - < smoke.py
    curl --noproxy 127.0.0.1 -fsS --max-time 4 http://127.0.0.1:8766/health | grep -q '"up"'
}
if [[ ${1-} == check ]]; then
    check "$name"
    exit
fi
base=$(cat image.id)
[[ $base =~ ^sha256:[0-9a-f]{64}$ ]]
scratch=$(mktemp -d)
old=
new=
switching=no
commit=
finish() {
    result=$?
    trap - EXIT
    set +e
    if [[ $switching == yes ]]; then
        if [[ -n $commit ]]; then printf '%s\n' "$commit" > "$state/failed"; fi
        [[ -z $new ]] || docker rm -f "$new" >/dev/null
        if [[ -n $old ]]; then
            echo "Restoring previous gateway" >&2
            docker rename "$old" "$name" && docker start "$old" && check "$old" ||
                echo "RESTORE FAILED: check Docker and port 8766" >&2
        fi
    fi
    rm -rf -- "$scratch"
    exit "$result"
}
trap finish EXIT
trap 'exit 1' TERM INT
config="$state/gateway.env"
case ${1-} in
    install)
        docker load -i image.tar
        docker image inspect "$base" >/dev/null
        if [[ ! -e $config ]]; then
            (set -C; openssl rand -hex 24 | sed 's/^/VISION_TOKEN=/' > "$config")
        fi
        image=$base
        ;;
    sync)
        repo="$HOME/vision-releases.git"
        git --git-dir="$repo" fetch --no-tags --depth=1 origin refs/heads/deploy/vision
        commit=$(git --git-dir="$repo" rev-parse --verify 'FETCH_HEAD^{commit}')
        if [[ -f "$state/failed" && $(cat "$state/failed") == "$commit" ]]; then
            echo "Skipping previously failed release $commit" >&2
            exit 1
        fi
        if [[ $(docker inspect --type container -f '{{index .Config.Labels "vision.commit"}}' "$name" 2>/dev/null) == "$commit" ]]; then
            check "$name"
            exit
        fi
        for file in requirements.txt Dockerfile app.py providers.py; do
            git --git-dir="$repo" cat-file blob "$commit:projects/vision/gateway/$file" > "$scratch/$file"
        done
        (cd "$scratch" && sha256sum -c "$OLDPWD/runtime.sha256") || {
            echo "Runtime changed. Install a reviewed offline bundle first." >&2; exit 1;
        }
        # Never execute a Dockerfile, setup script or dependency installer from the branch.
        tag="vision-gateway:base-${base#sha256:}"
        docker tag "$base" "$tag"
        printf 'FROM %s\nCOPY --chmod=644 app.py providers.py /srv/\n' "$tag" > "$scratch/Dockerfile"
        image=$(docker build --network none --pull=false -q "$scratch")
        ;;
    *) echo "Usage: deploy.sh install|sync|check" >&2; exit 2 ;;
esac
[[ -f $config && ! -L $config && -O $config && $(stat -c %a "$config") == 600 ]]
grep -Eq '^VISION_TOKEN=[[:graph:]]{24,}$' "$config"
if docker container inspect "$name" >/dev/null 2>&1; then
    [[ $(docker inspect -f '{{index .Config.Labels "vision.managed"}}' "$name") == yes ]] ||
        { echo "Unmanaged container, refusing to replace" >&2; exit 1; }
    if [[ $1 == sync && $(docker inspect -f '{{.Image}}' "$name") == "$image" ]]; then
        check "$name"
        exit
    fi
    old=$(docker inspect -f '{{.Id}}' "$name")
    docker rename "$old" "$name-previous"
    switching=yes
    docker stop -t 8 "$old" >/dev/null
fi
switching=yes
new=$(docker create --name "$name" --label vision.managed=yes --label "vision.commit=$commit" --restart unless-stopped \
    --read-only --cap-drop ALL --security-opt no-new-privileges --memory 512m --pids-limit 128 \
    --log-opt max-size=5m --log-opt max-file=2 --env-file "$config" \
    -p 127.0.0.1:8766:8766 "$image")
docker start "$new" >/dev/null
check "$new"
switching=no
if [[ -n $old ]]; then docker rm "$old" >/dev/null; fi
echo "Running $image"
