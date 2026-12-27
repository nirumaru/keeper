# keeper

A library to learn everything in, kept by Mnemon, its librarian.

## Desktop game (in progress)

One finished bay, modelled in Blender and shown in Unreal Engine 5.8. Nothing here is downloaded:
the textures, models and level are all made by scripts.

```
python art/textures.py                                          # needs numpy, opencv-python, pillow
blender -b --factory-startup --python art/bay.py                # needs Blender 5.2
sh game/Scripts/run.sh textures,meshes,materials,visitor,level  # needs Unreal Engine 5.8
```

Then open `game/Keeper.uproject`. W A S D walks and the mouse looks around.
Unreal's cache is set to `D:/UnrealCache` in `game/Config/DefaultEngine.ini`; change it to suit your disk.

## Web version

The first version of the library, with Mnemon in it.

```
npm install
npm run dev
```
