import os
import random
import uuid
import edge_tts

VOICE_DIR = os.path.join(os.path.dirname(__file__), "voice_cache")
VOICE = "en-US-AndrewMultilingualNeural"

REMINDER_PHRASES = [
    "You assholes, wake up and study! Stop wasting your damn time!",
    "Get your lazy asses off the bed and study right now! Move it!",
    "What the hell is wrong with you? Exam is coming and you're doing nothing! Study!",
    "Wake up you useless pieces of crap! Your future is slipping away! Study!",
    "Oi trash! Yeah you! Stop scrolling and hit those books before I lose my mind!",
    "You think you're smart? Then prove it! Study you absolute idiots!",
    "Get a grip you losers! Every second you waste is another L you're taking! Study!",
    "Hello? Brains empty? No shit. That's what happens when you don't study! Move!",
    "You absolute donuts! Get your act together and study! Now now now!",
    "Stop being a pathetic waste of space and pick up a damn book! Study!",
    "Listen up dipsticks! Your future is on the line! Get studying!",
    "You call that effort? I've seen more drive in a dead fish! Study harder!",
    "Wake the hell up! Your GPA is in the gutter and you're just sitting there! Go!",
    "You morons think studying is optional? Watch me prove you wrong! Get to it!",
    "Oh look another lazy bum doing nothing. Shocking. Absolutely shocking. Study!",
    "I swear if I catch you procrastinating one more time, I'll lose it! Study!",
    "You're not special. You're not exempt. You're just lazy. Now prove me wrong and study!",
    "Every moment you waste is a moment closer to failure. You want that? No? Then study!",
    "Get up, get your books, and get studying before I say something you'll regret! Move!",
    "You know what? Fine. Fail. See if I care. Oh wait, I do care, so STUDY DAMN IT!",
    "Stop making excuses and start making progress! Study you absolute legends!",
    "You think this is a joke? Your whole future is a joke if you don't start studying! Go!",
    "Alright listen up! From now on it's study time! No excuses! No breaks! Go go go!",
    "Don't make me come over there! Study right now or so help me!",
    "Pathetic. Absolutely pathetic. Now go study before I actually get angry.",
]


def get_random_phrase(name=None):
    phrase = random.choice(REMINDER_PHRASES)
    clean_name = " ".join(str(name).split()) if name else ""
    if clean_name:
        if phrase.startswith(("I ", "I'")):
            phrase = f"{clean_name}, {phrase}"
        else:
            phrase = f"{clean_name}, {phrase[0].lower()}{phrase[1:]}"
    return phrase


def cleanup_cache() -> None:
    if not os.path.isdir(VOICE_DIR):
        return
    for name in os.listdir(VOICE_DIR):
        if name.endswith(".mp3"):
            try:
                os.remove(os.path.join(VOICE_DIR, name))
            except OSError:
                pass


async def generate_voice(name=None):
    os.makedirs(VOICE_DIR, exist_ok=True)
    text = get_random_phrase(name)
    filepath = os.path.join(VOICE_DIR, f"reminder_{uuid.uuid4().hex}.mp3")
    communicate = edge_tts.Communicate(text, VOICE)
    await communicate.save(filepath)
    return filepath
