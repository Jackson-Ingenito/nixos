# Shared desktop: X11 + i3, Ly login screen, touchpad.
{ pkgs, ... }:

{
  services.xserver = {
    enable = true;
    autoRepeatDelay = 200;
    autoRepeatInterval = 35;
    windowManager.i3 = {
      enable = true;
      extraPackages = with pkgs; [ dmenu i3status i3lock ];
    };
  };

  services.displayManager.ly.enable = true;

  services.libinput = {
    enable = true;
    touchpad.naturalScrolling = true;
  };
}
