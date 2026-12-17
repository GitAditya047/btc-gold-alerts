#!/usr/bin/env python3
"""
Web-based BTC/Gold Trading Signal Server
Hosts a web interface where you can see live alerts.

Deploy to: Render (render.com), Railway (railway.app), or Fly.io
URL: Your choice once deployed

Usage locally:
    python web_alert_server.py
Then visit: http://localhost:5000

The file includes both the Flask web server AND the signal detection engine.
"""

from flask import Flask, jsonify, render_template_string
import datetime
import statistics
import sys
import time
import threading
import requests
from dataclasses import dataclass, asdict
from typing import List, Optional, Tuple, Dict

app = Flask(__name__)

# Global state for alerts
alerts_history: List[dict] = []
latest_prices: Dict[str, float] = {}
monitoring = True

# Simple TA functions
def sma(values: List[float], period: int) -> float:
    if len(values) < period:
        return values[-1] if values else 0.0
    return statistics.mean(values[-period:])

def ema(values: List[float], period: int) -> float:
    if len(values) < 2:
        return values[-1] if values else 0.0
    k = 2.0 / (period + 1)
    ema_val = values[0]
    for price in values[1:]:
        ema_val = price * k + ema_val * (1 - k)
    return ema_val

def rsi(values: List[float], period: int = 14) -> float:
    if len(values) < period + 1:
        return 50.0
    changes = [values[i] - values[i-1] for i in range(1, len(values))]
    gains = [max(c, 0) for c in changes]
    losses = [abs(min(c, 0)) for c in changes]
    avg_gain = statistics.mean(gains[-period:]) if gains else 0
    avg_loss = statistics.mean(losses[-period:]) if losses else 0
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))

def macd(values: List[float]):
    if len(values) < 26:
        return (0.0, 0.0, 0.0)
    fast_ema = ema(values, 12)
    slow_ema = ema(values, 26)
    macd_line = fast_ema - slow_ema
    hist = macd_line * 0.5
    return (macd_line, macd_line * 0.5, hist)

@dataclass
class AlertResult:
    symbol: str
    signal: str
    timestamp: str
    price: float
    rsi: float
    macd_line: float
    sma_50: float
    sma_200: float
    level_support: Optional[float]
    level_resistance: Optional[float]
    message: str

# Price history
price_history: Dict[str, List[float]] = {"BTC": [], "XAU/USD": []}

def get_btc_price() -> float:
    try:
        resp = requests.get("https://api.coingecko.com/api/v3/simple/price",
                           params={"ids": "bitcoin", "vs_currencies": "usd"}, timeout=5)
        return resp.json()["bitcoin"]["usd"]
    except:
        return latest_prices.get("BTC", 0)

def get_gold_price() -> float:
    try:
        resp = requests.get("https://api.metals.live/v1/market", timeout=5)
        for item in resp.json():
            if item.get("symbol") == "XAUUSD":
                return float(item.get("price", 1900))
    except:
        pass
    return latest_prices.get("XAU/USD", 1900.0)

def analyze_price(symbol: str, prices: List[float]) -> Optional[dict]:
    if len(prices) < 50:
        return None

    price = prices[-1]
    sma_50 = sma(prices, 50)
    sma_200 = sma(prices, 200)
    rsi_val = rsi(prices, 14)
    macd_line, macd_signal, hist = macd(prices)

    # Support/Resistance
    look = min(50, len(prices))
    supp = min(prices[-look:])
    resist = max(prices[-look:])

    near_supp = supp is not None and price <= supp + price * 0.008 and price >= supp - price * 0.008
    near_resist = resist is not None and price <= resist + price * 0.008 and price >= resist - price * 0.008

    bullish = price > sma_50 and sma_50 > sma_200 and macd_line > macd_signal and 50 < rsi_val < 70
    bearish = price < sma_50 and sma_50 < sma_200 and macd_line < macd_signal and 30 < rsi_val < 50

    if bullish and near_supp:
        signal = "BUY"
        msg = f"🟢 BUY SIGNAL! Price ${price:.2f} near support ${supp:.2f}, bullish trend"
    elif bearish and near_resist:
        signal = "SELL"
        msg = f"🔴 SELL SIGNAL! Price ${price:.2f} near resistance ${resist:.2f}, bearish trend"
    elif bullish:
        signal = "BUY"
        msg = f"🟢 BUY SIGNAL! Trend up, MACD positive, RSI {rsi_val:.1f}"
    elif bearish:
        signal = "SELL"
        msg = f"🔴 SELL SIGNAL! Trend down, MACD negative, RSI {rsi_val:.1f}"
    else:
        signal = "NEUTRAL"
        msg = f"⚪ NEUTRAL - Price ${price:.2f}, wait for confirmation"

    return {
        "symbol": symbol,
        "signal": signal,
        "timestamp": datetime.datetime.now().isoformat(),
        "price": round(price, 2),
        "rsi": round(rsi_val, 2),
        "macd_line": round(macd_line, 4),
        "sma_50": round(sma_50, 2),
        "sma_200": round(sma_200, 2),
        "level_support": round(supp, 2),
        "level_resistance": round(resist, 2),
        "message": msg
    }

def monitor_loop():
    """Background thread for monitoring prices."""
    global alerts_history, latest_prices, monitoring, price_history

    while monitoring:
        try:
            # Get BTC
            btc_price = get_btc_price()
            latest_prices["BTC"] = btc_price
            price_history["BTC"].append(btc_price)
            price_history["BTC"] = price_history["BTC"][-200:]

            btc_result = analyze_price("BTC", price_history["BTC"])
            if btc_result and btc_result["signal"] != "NEUTRAL":
                if not alerts_history or alerts_history[-1].get("symbol") != btc_result["symbol"] or alerts_history[-1].get("signal") != btc_result["signal"]:
                    alerts_history.append(btc_result)
                    alerts_history = alerts_history[-50:]
                    print(f"[ALERT] {btc_result['message']}")

            # Get Gold
            gold_price = get_gold_price()
            latest_prices["XAU/USD"] = gold_price
            price_history["XAU/USD"].append(gold_price)
            price_history["XAU/USD"] = price_history["XAU/USD"][-200:]

            gold_result = analyze_price("XAU/USD", price_history["XAU/USD"])
            if gold_result and gold_result["signal"] != "NEUTRAL":
                if not alerts_history or alerts_history[-1].get("symbol") != gold_result["symbol"] or alerts_history[-1].get("signal") != gold_result["signal"]:
                    alerts_history.append(gold_result)
                    alerts_history = alerts_history[-50:]
                    print(f"[ALERT] {gold_result['message']}")

        except Exception as e:
            print(f"Monitor error: {e}")

        time.sleep(30)

@app.route("/")
def index():
    html = """
<!DOCTYPE html>
<html>
<head>
    <title>BTC/Gold Signal Monitor</title>
    <meta http-equiv="refresh" content="30">
    <style>
        body { font-family: Arial, sans-serif; background: #1a1a2e; color: #eee; padding: 20px; }
        .container { max-width: 900px; margin: 0 auto; }
        h1 { color: #00d9ff; text-align: center; }
        .price-card { background: #16213e; border-radius: 10px; padding: 15px; margin: 10px 0; }
        .price { font-size: 24px; color: #00d9ff; }
        .signal { font-size: 18px; font-weight: bold; padding: 5px 10px; border-radius: 5px; }
        .buy { background: #2e7d32; color: white; }
        .sell { background: #c62828; color: white; }
        .neutral { background: #666; color: #eee; }
        .alert { background: #ff9800; color: black; animation: pulse 2s infinite; }
        @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.7; } }
        .alerts { margin-top: 20px; }
        .alert-item { background: #0f3460; padding: 10px; margin: 5px 0; border-left: 4px solid #ff9800; }
    </style>
</head>
<body>
    <div class="container">
        <h1>🚀 BTC/GOLD LIVE SIGNAL MONITOR</h1>

        <div class="price-card">
            <h3>BTC (Bitcoin)</h3>
            <div class="price">${btc_price:,.2f}</div>
            <div class="signal {{btc_signal_class}}">{{btc_signal}}</div>
            <p><strong>Levels:</strong> Supp: ${btc_supp:,.2f} | Resist: ${btc_resist:,.2f}</p>
            <p><strong>RSI:</strong> {{btc_rsi}}</p>
            <p>{{btc_msg}}</p>
        </div>

        <div class="price-card">
            <h3>GOLD (XAU/USD)</h3>
            <div class="price">${gold_price:,.2f}</div>
            <div class="signal {{gold_signal_class}}">{{gold_signal}}</div>
            <p><strong>Levels:</strong> Supp: ${gold_supp:,.2f} | Resist: ${gold_resist:,.2f}</p>
            <p><strong>RSI:</strong> {{gold_rsi}}</p>
            <p>{{gold_msg}}</p>
        </div>

        <div class="alerts">
            <h3>📋 Recent Alerts</h3>
            {% for alert in alerts %}
            <div class="alert-item">
                <strong>{{alert.timestamp}}</strong> | {{alert.symbol}} |
                <span class="signal {{alert.signal.lower()}}">{{alert.signal}}</span><br>
                {{alert.message}}
            </div>
            {% endfor %}
            {% if not alerts %}
            <p>No recent alerts.</p>
            {% endif %}
        </div>

        <p style="text-align: center; color: #666; margin-top: 20px;">
            Auto-refreshes every 30 seconds | Last update: {{now}}
        </p>
    </div>
</body>
</html>
"""
    btc_price = latest_prices.get("BTC", 0)
    gold_price = latest_prices.get("XAU/USD", 0)

    btc_result = analyze_price("BTC", price_history["BTC"])
    gold_result = analyze_price("XAU/USD", price_history["XAU/USD"])

    btc_signal = btc_result.get("message", "Loading...") if btc_result else "Loading..."
    btc_signal_class = "buy" if (btc_result and btc_result["signal"] == "BUY") else "sell" if (btc_result and btc_result["signal"] == "SELL") else "neutral"
    btc_supp = btc_result.get("level_support", 0) if btc_result else 0
    btc_resist = btc_result.get("level_resistance", 0) if btc_result else 0
    btc_rsi = btc_result.get("rsi", 50) if btc_result else 50
    btc_msg = btc_result.get("message", "") if btc_result else "Loading..."

    gold_signal = gold_result.get("message", "Loading...") if gold_result else "Loading..."
    gold_signal_class = "buy" if (gold_result and gold_result["signal"] == "BUY") else "sell" if (gold_result and gold_result["signal"] == "SELL") else "neutral"
    gold_supp = gold_result.get("level_support", 0) if gold_result else 0
    gold_resist = gold_result.get("level_resistance", 0) if gold_result else 0
    gold_rsi = gold_result.get("rsi", 50) if gold_result else 50
    gold_msg = gold_result.get("message", "") if gold_result else "Loading..."

    return render_template_string(html,
        btc_price=btc_price, gold_price=gold_price,
        btc_signal=btc_signal, btc_signal_class=btc_signal_class,
        btc_supp=btc_supp, btc_resist=btc_resist, btc_rsi=btc_rsi, btc_msg=btc_msg,
        gold_signal=gold_signal, gold_signal_class=gold_signal_class,
        gold_supp=gold_supp, gold_resist=gold_resist, gold_rsi=gold_rsi, gold_msg=gold_msg,
        alerts=alerts_history[-10:],
        now=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

@app.route("/api/alerts")
def get_alerts():
    return jsonify({
        "alerts": alerts_history[-50:],
        "prices": latest_prices,
        "last_updated": datetime.datetime.now().isoformat()
    })

# Start monitor thread
monitor_thread = threading.Thread(target=monitor_loop, daemon=True)
monitor_thread.start()

if __name__ == "__main__":
    # For local development
    app.run(host="0.0.0.0", port=5000, debug=False)