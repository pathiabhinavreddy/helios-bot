"""Closed-candle interpretations of QuantInsti and the supplied strategy notes."""
import statistics
from .indicators import ema

MODES = ('trama', 'volume_breakout', 'ma_cross', 'price_cross', 'rsi_reentry', 'trend_scalp')


def cross(previous, current):
    if previous <= 0 < current:
        return 'BUY'
    if previous >= 0 > current:
        return 'SELL'
    return 'WAIT'


def evaluate(mode, candles, metrics):
    if len(candles) < 100:
        return 'WAIT', 'Need 100 closed candles'
    previous, current = metrics[-2:]
    if mode == 'ma_cross':
        side = cross(previous['ema20'] - previous['ema50'],
                     current['ema20'] - current['ema50'])
        return side, 'EMA20/50 crossover' if side != 'WAIT' else 'Waiting for EMA20/50 crossover'
    if mode == 'price_cross':
        side = cross(previous['price'] - previous['ema20'],
                     current['price'] - current['ema20'])
        return side, 'Price/EMA20 crossover' if side != 'WAIT' else 'Waiting for price/EMA20 crossover'
    if mode == 'rsi_reentry':
        if previous['rsi'] <= 30 < current['rsi']:
            return 'BUY', 'RSI14 recovered above 30'
        if previous['rsi'] >= 70 > current['rsi']:
            return 'SELL', 'RSI14 returned below 70'
        return 'WAIT', 'Waiting for RSI14 reentry from 30/70'
    if mode == 'trend_scalp':
        closes = [bar['close'] for bar in candles]
        fast, slow = ema(closes, 9), ema(closes, 21)
        side = cross(fast[-2] - slow[-2], fast[-1] - slow[-1])
        if side == 'BUY' and current['price'] > current['vwap']:
            return side, 'EMA9/21 upward crossover above session VWAP'
        if side == 'SELL' and current['price'] < current['vwap']:
            return side, 'EMA9/21 downward crossover below session VWAP'
        return 'WAIT', 'Waiting for EMA9/21 crossover with VWAP confirmation'
    if mode != 'volume_breakout':
        raise ValueError('Unknown article strategy')
    closes = [bar['close'] for bar in candles[-32:]]
    returns = [right / left - 1 for left, right in zip(closes, closes[1:])]
    deviation = statistics.pstdev(returns[:-1])
    average_volume = statistics.mean(bar['volume'] for bar in candles[-31:-1])
    move = returns[-1]
    if deviation <= 0 or average_volume <= 0 or abs(move) <= deviation:
        return 'WAIT', 'Waiting for a move beyond prior 30-return standard deviation'
    volume = candles[-1]['volume']
    if volume == average_volume:
        return 'WAIT', 'Volume equals prior 30-bar average'
    direction = 1 if move > 0 else -1
    if volume < average_volume:
        direction *= -1
    side = 'BUY' if direction == 1 else 'SELL'
    return side, ('High-volume breakout continuation' if volume > average_volume
                  else 'Low-volume breakout reversal')
