{ config, pkgs, ...}:


{
   home.username = "Jackson";
   home.homeDirectory = "/home/Jackson";
   programs.git.enable = true;
   home.stateVersion = "26.05";
   programs.bash = {
       enable = true;
       shellAliases = {
           btw = "echo I use nixos, btw";
       };
   };

}
