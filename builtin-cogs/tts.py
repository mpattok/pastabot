from discord.ext import commands
from gtts import gTTS
import os
from piper import PiperVoice
import re
import shutil
import subprocess
import sys
import time
import wave

from app import App, Auth, command
from tools.lru import LRU


def timeit(f, *args, **kwargs):
    t0 = time.time()
    x = f(*args, **kwargs)
    t1 = time.time()
    return x, t1 - t0


def file_exists(path):
    try:
        os.rename(path, path)
    except:
        return False
    return True


async def log_and_send(msg, ctx=None) -> None:
    print(msg)
    if ctx is not None:
        await ctx.send(msg)

# an LRU cache associating Piper TTS voice names to loaded voices


class PiperCache:
    def __init__(self, cap: int = 5):
        self.lru: LRU[str, PiperVoice] = LRU(cap=cap)

    def __getitem__(self, name: str) -> PiperVoice:
        return self.lru[name]

    def __setitem__(self, name: str, voice: PiperVoice) -> None:
        self.lru[name] = voice

    def __len__(self):
        return len(self.lru)

    def __delitem__(self, name: str) -> None:
        del self.lru[name]

    def __contains__(self, name):
        return name in self.lru

    async def load(self, name: str, ctx: commands.Context | None = None) -> PiperVoice:
        if name in self:
            return self[name]
        os.makedirs('piper', exist_ok=True)
        path = os.path.join('piper', f'{name}.onnx')
        log_loading = True
        if not file_exists(path):
            log_loading = False
            await log_and_send(f'Downloading Piper voice {name}...', ctx)
            _, t = timeit(subprocess.run, [sys.executable, '-m', 'piper.download_voices',
                                           '--download-dir', 'piper', name])
            if not file_exists(path):
                raise ValueError(
                    f'Failed to download Piper voice {name} (took {t:.2f}s)')
            await log_and_send(f'Downloading Piper voice {name} took {t:.2f}s. Loading it...', ctx)
        if log_loading:
            await log_and_send(f'Loading piper voice {name}...', ctx)
        self[name], t = timeit(PiperVoice.load, path)
        await log_and_send(f'Loading piper voice {name} took {t:.2f}s', ctx)
        return self[name]


async def generate(speech: str, msgid: str, voices: PiperCache, lang: str = 'en', tld: str = 'co.uk', ctx: commands.Context | None = None) -> tuple[str | None, str | None]:
    os.makedirs(f'tts/{msgid}', exist_ok=True)

    def gen_with_args(use_lang: bool, use_tld: bool) -> tuple[str | None, str | None]:
        try:
            if use_lang and use_tld:
                gTTS(speech, lang=lang, tld=tld).save(
                    f"tts/{msgid}/{msgid}.mp3")
            elif use_lang:
                gTTS(speech, lang=lang, tld='co.uk').save(
                    f"tts/{msgid}/{msgid}.mp3")
            elif use_tld:
                gTTS(speech, lang='en', tld=tld).save(
                    f"tts/{msgid}/{msgid}.mp3")
            else:
                gTTS(speech, lang='en', tld='co.uk').save(
                    f"tts/{msgid}/{msgid}.mp3")
            return (f"{msgid}.mp3", f"tts/{msgid}")
        except:
            if use_lang and use_tld:
                return gen_with_args(True, False)
            elif use_lang:
                return gen_with_args(False, True)
            elif use_tld:
                return gen_with_args(False, False)
            else:
                try:
                    gTTS('nonempty', lang='en', tld='co.uk').save(
                        f'tts/{msgid}/{msgid}.mp3')
                    return None, None
                except:
                    raise ValueError(
                        f'Cannot generate speech for "{speech}" with tld={tld}, lang={lang}')
    if tld != 'piper':
        return gen_with_args(True, True)
    voice = await voices.load(lang, ctx)
    with wave.open(f'tts/{msgid}/{msgid}.wav', 'wb') as wav_file:
        voice.synthesize_wav(speech, wav_file)
    return (f'{msgid}.wav', f'tts/{msgid}')


def clean_msg(msg):
    ignore = ["!", "http", ":", "<"]
    keep_capital = ["AI", "VR", "NHS"]

    def map_word(word):
        if True in map(lambda x: word.startswith(x), ignore): return ''
        if word == word.upper() and word not in keep_capital:
            return word.lower()
        return word
    return ' '.join(map(map_word, re.split('() ', msg)))


class TTS(commands.Cog):
    def __init__(self, app: App):
        self.app: App = app
        self.voices: PiperCache = PiperCache()

    async def speak(self, ctx, filename, filedir) -> None:
        if filename is None or filedir is None:
            return
        try:
            vc = await self.app.connect_to_vc(ctx)
            # async with self.app.musicq.lock:
            #    self.app.musicq.add(
            #        f'{filedir}/{filename}', dir_to_rm=filedir, vc=vc, track=1)
            self.app.musicq.add(vc, 1, f'{filedir}/{filename}',
                                after=lambda: shutil.rmtree(filedir),
                                audio_filter='volume=1.5')
        except Exception as e:
            await ctx.send(f'tts.speak: {e}')
            raise

    async def add_tts(self, ctx, user_id, tld, lang) -> None:
        async with self.app.config as config:
            config.get_or('tts', {}).get_or(str(user_id), {})[
                str(ctx.channel.id)] = {'tld': tld, 'lang': lang}

    async def remove_tts(self, ctx, user_id) -> None:
        async with self.app.config as config:
            if 'tts' not in config:
                return
            if str(user_id) not in config['tts']:
                return
            if str(ctx.channel.id) not in config['tts'][str(user_id)]:
                return
            del config['tts'][str(user_id)][str(ctx.channel.id)]

    @command(help='Activate TTS. For yourself, use !tts [tld (e.g. us or co.uk)] [lang (e.g. en)]. Default is co.uk en', auth=Auth.TRUSTED)
    async def tts(self, ctx, user_id=None, tld=None, lang=None) -> None:
        if lang is None and user_id is not None and len(user_id) < 8:
            lang, tld, user_id = tld, user_id, None
        if user_id is None:
            user_id = str(ctx.author.id)
        if tld is None:
            tld = "co.uk"
        if lang is None:
            lang = 'en'
        if user_id != str(ctx.author.id) and await self.app.auth.reject(ctx, Auth.MODERATOR):
            return
        await self.remove_tts(ctx, user_id)
        await self.add_tts(ctx, user_id, tld, lang)

    @command(help='Deactivate TTS')
    async def notts(self, ctx, user_id=None) -> None:
        if user_id is None:
            user_id = str(ctx.author.id)
        if user_id != str(ctx.author.id) and await self.app.auth.reject(ctx, Auth.MODERATOR):
            return
        await self.remove_tts(ctx, user_id)

    @command(help='Get list of TLDs for TTS')
    async def vtts(self, ctx) -> None:
        await ctx.send("""Available tts accents:
Australia - com.au
United Kingdom - co.uk
United States - us
Canada - ca
India - co.in
Ireland ie
South Africa - co.za
Nigeria - com.ng""")

    @command(help='Check if you have TTS on in this channel')
    async def checktts(self, ctx) -> None:
        try:
            entry = self.app.config['tts'][str(
                ctx.author.id)][str(ctx.channel.id)].json_ref()
            await ctx.send(f'You have TTS on: {entry}')
        except:
            await ctx.send('You do not have TTS on in this channel')

    @command(help='Show info on using Piper TTS')
    async def piper(self, ctx) -> None:
        msg = '''To use a piper voice, use `!tts piper [voice code]`.
        You can get voice codes from https://rhasspy.github.io/piper-samples
        (choose parameters and copy the code, which looks like en_US-amy-medium'''
        await ctx.send(msg)

    @commands.Cog.listener()
    async def on_message(self, msg) -> None:
        ctx = await self.app.bot.get_context(msg)
        try:
            entry = self.app.config['tts'][str(
                ctx.author.id)][str(ctx.channel.id)].json_ref()
        except:
            return
        assert isinstance(entry, dict)
        if msg.content.startswith("!"):
            return
        content = clean_msg(msg.content.replace(
            '(', ' ').replace(')', ' ').replace('https', ' https'))
        if content.strip() == '':
            return
        assert isinstance(entry['lang'], str)
        assert isinstance(entry['tld'], str)
        filename, filedir = await generate(content, str(msg.id), self.voices, entry['lang'], entry['tld'], ctx)
        await self.speak(ctx, filename, filedir)
        async with self.app.config as config:
            config['tts'][str(ctx.author.id)][str(
                ctx.channel.id)]['time'] = str(int(time.time()))

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if 'tts' not in self.app.config:
            return
        to_load = {}
        for user in self.app.config['tts'].iter_value(str):
            for channel in self.app.config['tts'][user].iter_value(str):
                entry = self.app.config['tts'][user][channel].json_ref()
                assert isinstance(entry, dict)
                if entry['tld'] != 'piper':
                    continue
                if 'time' not in entry:
                    continue
                voice = entry['lang']
                t = int(str(entry['time']))
                if voice in to_load:
                    to_load[voice] = max(to_load[voice], t)
                else:
                    to_load[voice] = t
        to_load_sorted = sorted(
            list(to_load), key=lambda voice: to_load[voice], reverse=True)
        if self.voices.lru.cap > 0:
            to_load_sorted = to_load_sorted[:self.voices.lru.cap]
        for voice in to_load_sorted:
            self.voices[voice] = await self.voices.load(voice)
