"""Run from the checkout with Python, numpy, Pillow, skia-python, Windows fonts and ffmpeg."""
from pathlib import Path
from functools import lru_cache
from math import sin, cos, pi
import subprocess, sys, wave, tempfile
import numpy as np
from PIL import Image
import skia as sk

out = Path(__file__).parent
W,H,FPS,seconds = 1920,1080,30,36
white,soft,red,blue,ink = 0xfff6f6ff,0xffbbc4e0,0xffff526a,0xff9eaaff,0xff091022
face = [sk.Typeface.MakeFromFile('C:/Windows/Fonts/'+s+'.ttf')
        for s in ('seguisb','seguibl','consola','consolab')]
surface = sk.Surface(W,H)
c = surface.getCanvas()

# Extract the existing mark and wordmark from their navy backing.
logo = np.array(Image.open('docs/assets/discord-blood-logo.png').convert('RGBA'))
logo[:,:,3] = np.clip((logo[:,:,:3].max(2).astype(float)-43)*1.45,0,255)
mark = sk.Image.fromarray(logo[115:437,125:423].copy(),colorType=sk.ColorType.kRGBA_8888_ColorType)
lockup = sk.Image.fromarray(logo[115:437,125:1475].copy(),colorType=sk.ColorType.kRGBA_8888_ColorType)

def ease(t,start,d=1):
    x = min(1,max(0,(t-start)/d))
    return .5-.5*cos(x*pi)

def paint(color,a=1,stroke=0):
    p=sk.Paint(Color=color, AntiAlias=True)
    p.setAlphaf(min(1,max(0,a)))
    if stroke:
        p.setStyle(sk.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(sk.Paint.kRound_Cap)
    return p

@lru_cache(None)
def font(size,style):
    f=sk.Font(face[style],size)
    f.setSubpixel(True)
    return f

def text(s,x,y,size,col=white,a=1,style=0,left=False):
    f=font(size,style)
    w=f.measureText(s)
    if not left: x-=w/2
    assert x>=0 and x+w<=W, s
    c.drawString(s,x,y,f,paint(col,a))
    return w

def picture(img,x,y,w,a):
    h=w*img.height()/img.width()
    c.drawImageRect(img,sk.Rect.MakeXYWH(x-w/2,y-h/2,w,h),sk.SamplingOptions(sk.FilterMode.kLinear),paint(white,a))

def dot(x,y,col,a,r=13):
    for i in range(1,9):
        c.drawCircle(x,y,r+i*4,paint(col,.024*a))
    c.drawCircle(x,y,r,paint(col,a))

def background(t):
    c.clear(ink)
    # Paired curves echo the two colors and the orbit in the brand mark.
    for k,color in enumerate((0xff657afe,0xfff02b53)):
        c.save()
        if k: c.translate(W,H); c.rotate(180)
        for j in range(24):
            y=120+90*sin(t*.36+k*3+j*.047)
            p=sk.Path()
            p.moveTo(-30,480-j*12+y)
            p.cubicTo(380+j*9,-320+y+j*3,1020,250-j*14,2030,-180+y-j*4)
            c.drawPath(p,paint(color,.09+.16*(1-j/24),1.8))
        c.restore()

def message(y,bot,a,typed=10):
    x=531
    if bot:
        picture(mark,x,y,108,a)
    else:
        c.drawCircle(x,y,52,paint(0xff5364dd,a))
        text('Y',x,y+21,59,white,a,1)
    text('Echo' if bot else 'You',623,y-12,46,red if bot else blue,a,1,True)
    if bot:
        c.drawRoundRect(sk.Rect.MakeXYWH(748,y-48,94,42),9,9,paint(0xff505ed4,a))
        text('APP',795,y-16,30,white,a,1)
    s='hello' if bot else '!say hello'[:typed]
    w=text(s,623,y+76,75,white,a,0,True)
    if typed<10: c.drawRect(sk.Rect.MakeXYWH(631+w,y+18,4,68),paint(blue,a))

def chat(t,a,reply=False):
    c.drawRoundRect(sk.Rect.MakeXYWH(384,238,1152,604),45,45,paint(0xff181f36,a))
    c.drawRoundRect(sk.Rect.MakeXYWH(384,238,1152,604),45,45,paint(0xff39405c,a,2))
    text('#',478,335,64,soft,a,1)
    text('bot-lab',535,334,52,white,a,0,True)
    c.drawLine(386,383,1534,383,paint(soft,.2*a,2))
    message(496,False,a,10 if reply else max(0,int((t-6.5)*4.6)))
    if reply:
        b=ease(t,24.9,1.25)
        for i in range(3):
            c.drawCircle(511+i*30,702+7*sin(6*t-i),8,paint(soft,a*(1-b)))
        message(699+28*(1-b),True,a*b)

def frame(t):
    background(t)
    if t<6:
        a=1-ease(t,4.75,1.2)
        b=ease(t,0,1.7)
        picture(mark,960,310+160*(1-b),216+44*(1-b),a)
        f=font(126,1)
        x=960-f.measureText('Build a Discord bot')/2
        text('Build a Discord bot',x,582,126,white,a*b,1,True)
        d=ease(t,1.1,1.25)*a
        text('in Blood.',960,737,139,red,d,1)
        text('discord.blood',960,859,52,soft,d,2)
    if 5<t<11.8:
        a=ease(t,5.1,1)*(1-ease(t,10.5,1.2))
        chat(t,a)
        text('Type a command in Discord.',960,948,57,white,a)
    if 9<t<24:
        # Carry the message into the handler, then carry the reply back.
        b=ease(t,9.45,2.8)
        d=ease(t,20.5,2.9)
        x=959-656*b+1314*ease(t,12,8.6)-658*d
        y=614-90*sin(pi*b)+90*sin(pi*d)
        a=ease(t,9,0.7)*(1-ease(t,23,0.9))
        dot(x,y,red if t>16.8 else blue,a)
    if 11<t<23:
        a=ease(t,11,1.35)*(1-ease(t,21.5,1.4))
        text('echo_bot/main.blood',960,241,44,soft,a,2)
        for j,(title,code,highlight,col) in enumerate((
            ('Your bot gets a message.','.Event(.MessageCreate(message))','MessageCreate',blue),
            ('Echo removes the command.','let text: str = message.content[5..].trim()','[5..]',red))):
            v=a*(ease(t,16.65,.95) if j else 1-ease(t,15.8,.85))
            text(title,960,399,92,white,v,1)
            f=font(59,2)
            x=960-f.measureText(code)/2
            first,last=code.split(highlight)
            x+=text(first,x,545,59,white,v,2,True)
            x+=text(highlight,x,545,59,col,v,3,True)
            text(last,x,545,59,white,v,2,True)
        trim=ease(t,17.55,1.85)
        start=960-font(112,3).measureText('hello')/2
        visible=a*ease(t,12,1.1)
        text('!say',start-30-200*trim,795,112,blue,visible*(1-trim),3)
        text('hello',start+154*(1-trim),795,112,white,visible,3,True)
        text('hello',start+154*(1-trim),795,112,red,visible*trim,3,True)
        c.drawLine(303,614,1617,614,paint(soft,.2*a,2))
        c.drawLine(303,614,303+1314*ease(t,12,8.6),614,paint(blue,.8*a,3))
    if 22.8<t<30:
        a=ease(t,22.8,1.3)*(1-ease(t,28.6,1.35))
        chat(t,a,True)
        text('Echo sends it back to the channel.',960,948,57,white,a*ease(t,24.8,1.4))
    if t>29:
        a=ease(t,29.1,1.45)
        picture(lockup,960,368,1200,a)
        text('A Discord bot library for Blood',960,607,77,white,a,1)
        b=ease(t,30.3,1.2)
        text('Try the echo bot',960,757,53,soft,b)
        text('github.com/RimunAce/discord.blood',960,849,62,blue,b,3)
        text('Pre-alpha   /   For experiments',960,970,40,soft,b)
    return surface.makeImageSnapshot().toarray()

def score(path):
    rate=48000
    mix=np.zeros((rate*seconds,2))
    def note(start,key,dur,gain,pan=0,pad=False):
        i=int(start*rate)
        t=np.arange(min(int(rate*dur),len(mix)-i))/rate
        phase=2*pi*440*2**((key-69)/12)*t
        if pad:
            env=np.sin(pi*t/dur)**2
            v=.6*np.sin(phase)+.4*np.sin(phase*1.002)+.14*np.sin(phase*2)
        else:
            env=(1-np.exp(-90*t))*np.exp(-2.9*t/dur)*(1-t/dur)**2
            v=np.sin(phase+.48*np.exp(-6*t)*np.sin(phase*2))+.12*np.sin(phase*3)
        mix[i:i+len(t)] += (env*v*gain)[:,None]*[1-pan,1+pan]
    for j,ch in enumerate(((38,57,64,66),(35,54,62,69),(31,55,59,66),
                           (33,52,59,62),(35,54,61,69),(38,57,64,66))):
        for k,key in enumerate(ch):
            note(j*6-.0,key,7.6,.11 if k else .16,(k-1)*.16,True)
            note(j*6+k*.75,key,4,.085,(k-2)*.14)
        for k in (2,1,3):
            note(j*6+5.25-k*.54,ch[k]+12,2.8,.034,(-1)**k*.32)
    for t,key in [(8.8,78),(12,74),(17.6,76),(25.4,73),(25.72,78),(30.65,81)]:
        note(t,key,3,.08)
    for delay,g in [(.35,.19),(.71,.12)]:
        n=int(rate*delay)
        mix[n:]+=mix[:-n,::-1]*g
    mix[-rate*3:]*=np.linspace(1,0,rate*3)[:,None]
    with wave.open(str(path),'wb') as wav:
        wav.setparams((2,2,rate,0,'NONE',''))
        wav.writeframes((mix*23500/np.max(abs(mix))).astype('<i2').tobytes())

if __name__=='__main__':
    if 'preview' in sys.argv:
        sheet=Image.new('RGB',(1200,1014))
        for i,t in enumerate([3,9,14,19,24.5,27,31,34,35]):
            im=Image.fromarray(frame(t)[:,:,2::-1])
            sheet.paste(im.resize((400,225)),(i%3*400,i//3*225))
        sheet.crop((0,0,1200,675)).save(Path(tempfile.gettempdir())/'opencode/db-preview.png')
    else:
        with tempfile.TemporaryDirectory() as tmp:
            audio=Path(tmp)/'score.wav'
            score(audio)
            with subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgra',
                '-s','1920x1080','-r',str(FPS),'-i','-','-i',str(audio),'-c:v','libx264',
                '-crf','17','-preset','fast','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k',
                '-movflags','+faststart',str(out/'discord.blood.mp4')],stdin=subprocess.PIPE) as proc:
                for i in range(seconds*FPS):
                    proc.stdin.write(frame(i/FPS).tobytes())
                proc.stdin.close()
                if proc.wait(): raise RuntimeError('Encoding failed')
