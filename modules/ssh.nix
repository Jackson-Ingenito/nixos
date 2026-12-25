{ ... }:

{
  services.openssh = {
    enable = true;
    settings = {
      PasswordAuthentication = false;# only SSH keys can log in
      KbdInteractiveAuthentication = false;
      PermitRootLogin = "no";
    };
  };
    users.users.Jackson.openssh.authorizedKeys.keys = [
    # "ssh-ed25519 AAAA... Jackson@surface"
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDze4ZJJcNFaydrE2ZDr0ebLUo7ha6fdrHwFR+H9DojA Jackson@surface"
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAQLSoJvkA5ggKZz7kyZKe4E3tF27POBiGGwczUAIDdn Jackson@mantle"
  ];
}
