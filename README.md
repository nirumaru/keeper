# keeper

A library to learn everything in, kept by Mnemon, its librarian.

## Desktop game

The whole library, modelled in Blender and shown in Unreal Engine 5.8: a round room for Mnemosyne and
her nine Muses, with an olive tree in a pool under the open eye of the dome. Its 31,500 books and
scrolls are separate objects, so each can come to hold a piece of knowledge. Mnemon, the owl-headed
librarian, stands by the pool and turns to look at you; his mind and voice, and the lectern, come
next. Nothing here is downloaded: the textures, models, controls and level are all made by scripts.

```
python art/textures.py                                          # needs numpy, opencv-python, pillow
blender -b --factory-startup --python art/library.py            # needs Blender 5.2
blender -b --factory-startup --python art/mnemon.py             # his cloak is draped by simulation
sh game/Scripts/run.sh textures,meshes,materials,visitor,mnemon,level  # needs Unreal 5.8
```

Then open `game/Keeper.uproject`. The mouse looks, W A S D walks, Shift runs, the wheel zooms, and Esc
shows the pointer.
Unreal's cache is set to `D:/UnrealCache` in `game/Config/DefaultEngine.ini`; change it to suit your disk.

## Web version

The first version of the library, with Mnemon in it.

```
npm install
npm run dev
```
