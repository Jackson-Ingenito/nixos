# Shared by every machine: user, networking, packages, Nix settings.
{ pkgs, unstable, ... }:

{
  # Configure network connections interactively with nmcli or nmtui.
  networking.networkmanager.enable = true;

  time.timeZone = "America/New_York";

  users.users.Jackson = {
    isNormalUser = true;
    extraGroups = [ "wheel" "video" ];  # wheel: sudo; video: brightness control
    packages = with pkgs; [
      tree
    ];
  };

  programs.firefox.enable = true;

  programs.neovim = {
    enable = true;
    defaultEditor = true;
  };

  environment.systemPackages = with pkgs; [
    vim
    micro
    wget
    git
    alacritty
    fastfetch
    xwinwrap
    xterm
    xclip
    cmatrix
    neovim
    brightnessctl
    pulseaudio        # provides pactl for the volume keys
    scrot
    unstable.linecast
    htop
    kile
    #texlive.combined.scheme-small  # comes back on CORE with the LaTeX projects
  ];

  environment.localBinInPath = true;   # ~/.local/bin on PATH (eyeball)
  nixpkgs.config.allowUnfree = true;

  fonts.packages = with pkgs; [
    nerd-fonts.jetbrains-mono
  ];

  nix.settings.experimental-features = [ "nix-command" "flakes" ];
}
