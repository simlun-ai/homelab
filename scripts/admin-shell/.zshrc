if [[ -v _homelab_zdotdir ]]; then
    ZDOTDIR=$_homelab_zdotdir
    unset _homelab_zdotdir
else
    unset ZDOTDIR
fi
[[ ! -r ${ZDOTDIR-$HOME}/.zshrc ]] || source "${ZDOTDIR-$HOME}/.zshrc"
source "$_homelab_startup/../admin_session.sh"
unset _homelab_startup
