import discord
from discord.ext import commands
import json
import os
from pathlib import Path

from app import App, Auth, command


class Sounds(commands.Cog):
    def __init__(self, app: App):
        self.app: App = app

    @command(help='Clear the sound queue')
    async def clear(self, ctx) -> None:
        self.app.musicq.clear()
        await ctx.send("cleared the queue")

    def get_sound(self, sound, root=None):
        sounds = self.app.config['sounds']['prefix'].value(str)
        if root is None:
            root = str(sounds)
        parts = sound.split('/')
        subdirs = []
        for f in sorted(os.listdir(root)):
            subpath = os.path.join(root, f)
            if Path(subpath).is_dir():
                if len(parts) > 1 and parts[0].lower() in f.lower():
                    sub = self.get_sound('/'.join(parts[1:]), subpath)
                    if sub is not None:
                        return sub
                subdirs.append(subpath)
                continue
            if sound.lower() in f.lower():
                return subpath
        for subdir in subdirs:
            sub = self.get_sound(sound, subdir)
            if sub is not None:
                return sub
        return None

    @command(help='Play a sound by its name/path')
    async def sound(self, ctx, *sound) -> None:
        track_no = 0
        def not_track_specifier(arg: str) -> bool:
            prefix = 'track='
            if not arg.startswith(prefix):
                return True
            try:
                n = int(arg[len(prefix):])
                assert arg == f'{prefix}{n}'
                nonlocal track_no
                track_no = n
                return False
            except:
                return True
        sound = ' '.join(filter(not_track_specifier, sound)).strip()
        vc = await self.app.connect_to_vc(ctx)
        file = self.get_sound(sound)
        if file is None:
            await ctx.send('no such sound')
            return
        self.app.musicq.add(file, vc=vc, track=track_no, audio_filter='loudnorm')

    @command(help='Connect the bot to the VC you\'re in')
    async def join(self, ctx) -> None:
        await self.app.connect_to_vc(ctx)

    @command(help='Disconnect the bot from VC')
    async def leave(self, ctx) -> None:
        await ctx.voice_client.disconnect()

    @command(help='Stop the currently playing sound')
    async def stop(self, ctx, track: str | None = None) -> None:
        try:
            assert isinstance(track, str)
            track_no = int(track)
        except:
            track_no = None
        try:
            vc = ctx.guild.voice_client
            self.app.musicq.stop(vc, track_no)
        except Exception as e:
            await ctx.send(f'sounds.stop: {e}')

    def get_list(self, query, path: str | None = None):
        root = self.app.config["sounds"]["prefix"].value(str)
        if path is None:
            path = root
        parts = query.split('/')
        subdirs = []
        for f in sorted(os.listdir(path)):
            subpath = os.path.join(path, f)
            if not Path(subpath).is_dir():
                continue
            subdirs.append(subpath)
            if parts[0].lower() not in f.lower():
                continue
            if len(parts) > 1:
                sub = self.get_list("/".join(parts[1:]), subpath)
                if sub is not None:
                    return sub
                continue
            files = []
            dirs = []
            for f1 in sorted(os.listdir(subpath)):
                subsubpath = os.path.join(subpath, f1)
                name = subsubpath[(len(root) + 1):]
                if Path(subsubpath).is_dir():
                    dirs.append(name + "/")
                else:
                    files.append(name)
            return "\n".join(files + dirs)
        for subdir in subdirs:
            sub = self.get_list(query, subdir)
            if sub is not None:
                return sub
        return None

    @command(help='Get a list of sounds, optionally under a particular directory')
    async def sounds(self, ctx, query=None) -> None:
        if query is None:
            await ctx.send('sounds:')
            files = []
            dirs = []
            root = self.app.config['sounds']['prefix'].value(str)
            for path in sorted(os.listdir(root)):
                if Path(os.path.join(root, path)).is_dir():
                    dirs.append(path + '/')
                else:
                    files.append(path)
            await ctx.send('\n'.join(files + dirs))
            return
        res = self.get_list(query)
        if res is None:
            await ctx.send('No sounds found. Try with no arguments for root list')
        else:
            await ctx.send(f'{query} sounds:\n{res}')

    @command(auth=Auth.MODERATOR)
    async def dump_mixer(self, ctx, name) -> None:
        if not self.app.musicq.mixer:
            await ctx.send('no mixer')
            return
        self.app.musicq.mixer.dump(name)
        path = Path(name)
        if path.is_file():
            await ctx.send(file=discord.File(path))
            path.unlink()
        else:
            await ctx.send('dump failed')

    @command(auth=Auth.MODERATOR)
    async def single_sound(self, ctx, *sound) -> None:
        vc = await self.app.connect_to_vc(ctx)
        file = self.get_sound(' '.join(sound).strip())
        if file is None:
            await ctx.send('no such sound')
            return
        def after(err):
            if err: print('>>> single_sound finished with no erros')
            else: print(f'>>> single_sound error: {err!r}')
        original_encode = discord.opus.Encoder.encode
        def debug_encode(self: discord.opus.Encoder, pcm: bytes, frame_size: int) -> bytes:
            result = original_encode(self, pcm, frame_size)
            print(f'>>> debug_encode PCM: {len(pcm)} bytes\n\tOpus: {len(result)} bytes')
            return result
        original_send = vc.send_audio_packet
        def debug_send(data, *, encode=True):
            print(f'>>> debug_send sending audio packet:\n\t{len(data)} bytes, encode={encode}')
            try:
                result = original_send(data, encode=encode)
                print('>>> debug_send: packet sent successfully')
                return result
            except Exception as e:
                print(f'>>> debug_send: packet transmission failed: {e!r}')
                raise
        discord.opus.Encoder.encode = debug_encode
        vc.send_audio_packet = debug_send
        vc.play(discord.FFmpegPCMAudio(file), after=after)
        discord.opus.Encoder.encode = original_encode
        vc.send_audio_packet = original_send


    @command(auth=Auth.MODERATOR)
    async def vc_debug(self, ctx) -> None:
        vc = await self.app.connect_to_vc(ctx)
        member = vc.guild.me
        player = vc._player
        if member is None or member.voice is None or player is None:
            await ctx.send(f'None in ({member!r}, {member.voice!r}, {player!r})')
            return
        await ctx.send(f"""- Connected: {vc.is_connected()}
- Playing: {vc.is_playing()}
- Paused: {vc.is_paused()}
- Latency: {vc.latency}
- Average latency: {vc.average_latency}
- Channel: {vc.channel}
- Opus loaded: {discord.opus.is_loaded()}
- Server muted: {member.voice.mute}
- Self muted: {member.voice.self_mute}
- Suppressed: {member.voice.suppress}
- Speak permission: {vc.channel.permissions_for(member).speak}
- Player: {player}
- Thread alive: {player.is_alive()}
- Player error: {player._current_error}
- Source: {player.source}
- Source is Opus: {player.source.is_opus()}
- Discord version: {discord.__version__}""")