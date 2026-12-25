{ config, pkgs, ...}:

let
  link = path: config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/nixos/home/${path}";
in

{
   home.username = "Jackson";
   home.homeDirectory = "/home/Jackson";
   programs.git = {
     enable = true;
     settings = {
       user.name = "Jackson";
       user.email = "jacksoningenito@gmail.com";      
       init.defaultBranch = "main";         
     };
   };
   home.stateVersion = "26.05";
   programs.bash = {
       enable = true;
       shellAliases = {
           btw = "echo I use nixos, btw";
       };
   };
   xdg.configFile."i3/config".source = link "i3/config";
   xdg.configFile."i3/ascii-wallpaper.sh".source = link "i3/ascii-wallpaper.sh";
   xdg.configFile."alacritty/alacritty.toml".source = link "alacritty/alacritty.toml";
   xdg.configFile."micro/settings.json".source = link "micro/settings.json";
   home.file.".local/bin/eyeball".source = link "bin/eyeball";
   home.file."Programs/eyeball/eye2.py".source = link "eyeball/eye2.py";
}
