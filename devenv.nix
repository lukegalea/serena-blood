{
  pkgs,
  lib,
  config,
  inputs,
  ...
}:

{
  # Lean on purpose: the host (Arch/Omarchy) already provides clang (C23 #embed),
  # glslc, ffmpeg 8+ (zscale), cairo/icu/GLU headers, libxcb, Vulkan drivers and
  # the Noto/DejaVu/Liberation fonts that Bloodshot's linux-headless section
  # requires. Nix-wrapped clang would shadow the system compiler and lose
  # /usr/include, breaking Bloodshot film builds — so it is deliberately absent.
  packages = [
    pkgs.gh
    pkgs.git
    pkgs.jq
    pkgs.gnutar
    pkgs.xz
  ];

  languages.python = {
    enable = true;
    version = "3.13";
    uv.enable = true;
  };
  languages.javascript = {
    enable = true;
    package = pkgs.nodejs_24;
  };

  # Reads .env (OPENROUTER_API_KEY) into the environment.
  dotenv.enable = true;

  enterShell = ''
    source scripts/env/setup.sh
  '';

  enterTest = ''
    uv run pytest -m blood -v
  '';


  # https://devenv.sh/tasks/
  # tasks = {
  #   "myproj:setup".exec = "mytool build";
  #   "devenv:enterShell".after = [ "myproj:setup" ];
  # };


  # https://devenv.sh/git-hooks/
  # git-hooks.hooks.shellcheck.enable = true;

  # See full reference at https://devenv.sh/reference/options/
}
