# keeper

A library to learn everything in, kept by Mnemon, its librarian.

## Desktop game

The whole library, modelled in Blender and shown in Unreal Engine 5.8: a round room for Mnemosyne and
her nine Muses, with an olive tree in a pool under the open eye of the dome. Its 31,500 books and
scrolls are separate objects, so each can come to hold a piece of knowledge. Mnemon, the owl-headed
librarian, stands by the pool and turns to look at you; his mind and voice, and the lectern, come
next.

Bronze doors open on Yosemite Valley, drowned to make a fjord. The library stands on a wooded point in the
lake, facing the 900 m wall of El Capitan. The land is the real one, measured by the US Geological Survey:
the last kilometre and a half to 75 cm, and 98 km of mountains and coast beyond it. Four waterfalls drop
into pools and run down to the lake as streams, one of them through the village. Forests
and meadows stand where the aerial photographs show them. The lands of the Muses are gathered round the library,
most of them a few minutes' walk away:

| Muse | Knowledge | Her land |
| --- | --- | --- |
| Kleio | history | a great temple, half fallen |
| Euterpe | music | a golden lyre as tall as a tower, on an islet |
| Thaleia | comedy, the fields | a white village, its windmills and harbour |
| Melpomene | tragedy | a theatre that looks past the library to the great wall |
| Terpsichore | dance | a ring of stone dancers round a pool |
| Erato | love poetry | a round temple among roses and lavender |
| Polymnia | hymns | a monastery on towers of rock |
| Ourania | the stars | an observatory on El Capitan, under a turning golden sphere |
| Kalliope | epic song | a lighthouse, burning by day, where the lake narrows |

At the valley's end the gods have their hall on a summit. The land and its photographs are in the public
domain; the trees, grass, rocks and ground are scans from [Poly Haven](https://polyhaven.com) (CC0).
Everything else is made by scripts.

```
python art/textures.py                                          # needs numpy, opencv-python, pillow
blender -b --factory-startup --python art/library.py            # needs Blender 5.2
blender -b --factory-startup --python art/mnemon.py             # his cloak is draped by simulation
python art/fetch.py                                             # downloads the land, photographs and scans, about 3.5 GB
python art/scans.py                                             # turns the scanned plants and rocks into models
python art/plants.py
python art/terrain.py shape                                     # needs Visual Studio's C compiler
blender -b --factory-startup --python art/lands.py
python art/terrain.py brooks cliffs tiles masks scatter pack    # the streams go round the houses
sh game/Scripts/run.sh textures,meshes,materials,scenery        # needs Unreal 5.8
sh game/Scripts/run.sh land
sh game/Scripts/run.sh dressing                                 # these two need much memory: set KEEPER_ONLY to do a few models at a time
sh game/Scripts/run.sh visitor,mnemon,level
```

Then open `game/Keeper.uproject`. The mouse looks, W A S D walks, Shift goes faster, Space jumps, F takes
wing and lands again, and the wheel zooms. In the air and in water, Space rises and Left Ctrl
sinks; swimmers can also look down and go forward to dive. Esc shows the pointer
and the settings: mouse sensitivity, and flying speed along and up and down, which are remembered.
Unreal's cache is set to `D:/UnrealCache` in `game/Config/DefaultEngine.ini`; change it to suit your disk.

## Web version

The first version of the library, with Mnemon in it.

```
npm install
npm run dev
```
