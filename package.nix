{
  pkgs,
}:

pkgs.python3Packages.buildPythonApplication rec {
  name = "fmatrix";
  src = ./.;

  pyproject = true;
  build-system = with pkgs.python3Packages; [
    setuptools
  ];

  dependencies = with pkgs.python3Packages; [
    aiohttp
    certifi
    aiosqlite
    pillow
    matrix-nio
    spotipy
    requests
  ];
  nativeCheckInputs = [ pkgs.python3Packages.pythonImportsCheckHook ];
  pythonImportsCheck = [ "bot" "bot_commands" "lastfm_client" ];
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    python -m unittest discover -s tests -v
    runHook postCheck
  '';

  meta.mainProgram = "fmatrix";
}
