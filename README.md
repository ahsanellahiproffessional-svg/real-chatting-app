# Real Internet Chatting App

WhatsApp jaisi real-time chatting app jismein internet se asal users aa kar
ek dusre se chat kar sakte hain. Python, FastAPI aur WebSocket se bani hai.

## Features

- Naam aur room code se join karo — koi signup nahi
- Ek hi room code wale users ek dusre se live chat karte hain
- Online users ki list
- "Likh raha hai..." typing indicator
- Purane messages ki history (SQLite database mein save)
- Share link copy karke dost ko bhejo, woh seedha tumhare room mein aayega
- Mobile aur computer dono par chalti hai

## Apne computer par chalao (VS Code)

1. Is folder ko VS Code mein kholo.
2. Terminal mein ye commands chalao:

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

3. Browser mein `http://127.0.0.1:8000` kholo.
4. Test karne ke liye wahi link dusre browser tab ya dusre browser mein kholo,
   dusra naam likho, lekin room code wahi rakho. Dono taraf se message bhejo.

## Internet par live karo (Render)

App ko internet par lane ke liye usay ek server par deploy karna hoga.
Render ka free plan is ke liye kaafi hai:

1. Is folder ko GitHub par ek nayi repository mein push karo.
2. [render.com](https://render.com) par account banao aur GitHub connect karo.
3. **New → Web Service** choose karo aur apni repository select karo.
4. Render `render.yaml` file ko khud parh lega. Agar manually poochhe to:
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Deploy complete honay par tumhein ek public link milega,
   masalan `https://real-chatting-app.onrender.com`.
6. Woh link doston ko bhejo. Jo bhi link kholega, naam aur room code
   likh kar tumhari chat mein shamil ho jayega.

Note: Free plan par server kuch dair istemal na ho to so jata hai, is liye
pehla user aanay par link khulne mein thodi dair lag sakti hai. SQLite
database bhi free plan par restart ke baad saaf ho sakta hai, yani purane
messages hamesha ke liye save nahi rehte. Ye seekhne aur portfolio ke liye
theek hai; asal product ke liye PostgreSQL jaisi permanent database lagegi.

## Code kaise kaam karta hai

- `main.py` mein poori app hai: server bhi, chat page bhi.
- Jab user join karta hai, browser `/ws/{room}` par WebSocket connection
  banata hai.
- Server har room ke online users yaad rakhta hai.
- Ek user message bhejta hai to server usay database mein save karke
  usi room ke tamam users ko foran bhej deta hai. Yehi real-time chat hai.

Interview mein ye project is tarah explain karo: "Maine FastAPI aur
WebSocket se ek real-time multi-user chat app banayi hai jismein rooms,
online presence, typing indicators aur message history hai, aur usay
Render par deploy karke public link se users join kar sakte hain."
