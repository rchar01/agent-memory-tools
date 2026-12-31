#!/usr/bin/env bash
# Shared by the host launcher and the build inside the container.
check_source() {
    local path=$1
    if [[ $path == *:* || ! -f $path || $(realpath -e -- "$path") != "$PWD/$path" ]]; then
        echo "Missing or unsafe project file: $path" >&2
        exit 1
    fi
}

read_sources() {
    local path
    local -a fields
    sources=()
    check_source MANIFEST.in
    while read -r -a fields || [[ -n ${fields[*]:-} ]]; do
        [[ ${fields[0]:-} == include ]] || continue
        for path in "${fields[@]:1}"; do
            check_source "$path"
            sources+=("$path")
        done
    done < MANIFEST.in
}

prepare_dist() {
    if [[ -L dist || ( -e dist && ! -d dist ) ]]; then
        echo "Expected a local dist directory" >&2
        exit 1
    fi
    mkdir -p dist
}
