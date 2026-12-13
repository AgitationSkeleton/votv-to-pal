# VotV to Pal

Local Voices of the Void character-export conversion for https://github.com/AgitationSkeleton/pal-playermodels-vrm . Source and synthetic tests only: no game assets, PAKs, animations, models, textures or native binaries.

Requires Python 3.11+, requirements.txt, your installed game and a separately obtained UE Viewer/UModel distribution. The adapter targets UE4.27 exports and the known Kel/Omega rig.

    python -m pip install -r requirements.txt
    python -m unittest discover -s tests
    python tools/votv_extract.py --game "<WindowsNoEditor folder>" --umodel-source "<UModel folder>"
    python tools/convert.py work/raw/Game/meshes/kerfurAnthro/sk/kerfurOmegaV1.gltf work/converted/omega.glb --kind omega

Extraction reads your PAK into ignored work/raw. Conversion retains skins/UVs, maps humanoid bones, resolves diffuse materials from sidecars, generates supported screen-expression images, and includes Kel face/glasses/waist fixes and alpha-cutout geometry.

Material reconstruction needs exported .props.txt sidecars (with .mat fallback where available) and diffuse PNGs. Incomplete exports can give missing/white materials. Kel also requires exported standing/glasses references. Generic conversion expects glTF within work/raw; it is not a universal Unreal importer.

Use the importer repository's tools/package-model.py for data-only packs. Software is MIT-licensed; game assets retain original rights. Do not commit local outputs. No automatic publication occurs.
