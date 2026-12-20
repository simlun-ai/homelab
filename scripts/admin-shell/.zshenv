# Run the user's .zshenv first. It may select a different directory for .zshrc.
_homelab_startup=$ZDOTDIR
if [[ -v HOMELAB_USER_ZDOTDIR ]]; then
    export ZDOTDIR=$HOMELAB_USER_ZDOTDIR
    unset HOMELAB_USER_ZDOTDIR
else
    unset ZDOTDIR
fi
[[ ! -r ${ZDOTDIR-$HOME}/.zshenv ]] || source "${ZDOTDIR-$HOME}/.zshenv"
if [[ -v ZDOTDIR ]]; then
    _homelab_zdotdir=$ZDOTDIR
fi
ZDOTDIR=$_homelab_startup
