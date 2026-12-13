'use strict';
/**
 * strategy.js — the decision engine. Pure functions, zero network calls.
 *
 * This is the part that replicates HawkFi's "Automations": Auto-rebalance (AR),
 * Reshape Liquidity (RL), Auto-compound (AC), Auto-accumulate (AA), Take Profit (TP),
 * Stop Loss (SL), plus the cooldown / rate-limit gates HawkFi documents.
 *
 * Everything here is deterministic and unit-tested: same state + config + clock
 * always yields the same decision. The executor decides whether to actually act.
 */

/** DLMM hard cap: a position can span at most this many bins. */
const MAX_BINS_PER_POSITION = 69;

const ACTION = {
  HOLD: 'HOLD',
  REBALANCE: 'REBALANCE',
  RESHAPE: 'RESHAPE',
  COMPOUND: 'COMPOUND',
  ACCUMULATE: 'ACCUMULATE',
  TAKE_PROFIT: 'TAKE_PROFIT',
  STOP_LOSS: 'STOP_LOSS',
};

/** Which direction a rebalance is allowed to follow. Mirrors HawkFi's AR modes. */
const MODE = { UPDOWN: 'updown', UP: 'up', DOWN: 'down', SCHEDULE: 'schedule' };

function buildRange(activeBinId, binsBelow, binsAbove) {
  const width = binsBelow + binsAbove + 1;
  if (width > MAX_BINS_PER_POSITION) {
    throw new Error(
      `range ${binsBelow}-${binsAbove} spans ${width} bins, max is ${MAX_BINS_PER_POSITION}`
    );
  }
  if (binsBelow < 0 || binsAbove < 0) throw new Error('bin counts cannot be negative');
  return { lowerBinId: activeBinId - binsBelow, upperBinId: activeBinId + binsAbove };
}

/**
 * Equity = in-range value + unclaimed fees. depositValueUsd is the cost basis
 * captured when the position was opened (paper) or deposited (live).
 */
function equityUsd(state) {
  return Number(state.positionValueUsd || 0) + Number(state.feeUsd || 0);
}

function pnlPct(state) {
  const base = Number(state.depositValueUsd || 0);
  if (base <= 0) return 0;
  return (equityUsd(state) - base) / base;
}

/** Where is price relative to the position? */
function rangePosition(state) {
  const { activeBinId, lowerBinId, upperBinId } = state;
  if (activeBinId > upperBinId) return 'above';
  if (activeBinId < lowerBinId) return 'below';
  return 'in';
}

function cooldownRemainingMs(lastActionMs, cooldownMinutes, now) {
  if (!lastActionMs) return 0;
  const waitMs = Number(cooldownMinutes || 0) * 60_000;
  return Math.max(0, lastActionMs + waitMs - now);
}

/**
 * Decide what to do. Precedence: risk exits first, then position management,
 * then fee handling. A stop loss must never be blocked by a rebalance cooldown.
 */
function decide(state, cfg, now = Date.now()) {
  const ar = cfg.autoRebalance || {};
  const rl = cfg.reshape || {};
  const ac = cfg.compound || {};
  const aa = cfg.accumulate || {};
  const tp = cfg.takeProfit || {};
  const sl = cfg.stopLoss || {};
  const risk = cfg.risk || {};

  const pos = rangePosition(state);
  const pnl = pnlPct(state);
  const equity = equityUsd(state);
  const base = { activeBinId: state.activeBinId, range: { lowerBinId: state.lowerBinId, upperBinId: state.upperBinId }, inRange: pos === 'in', pnlPct: Number(pnl.toFixed(6)), equityUsd: Number(equity.toFixed(4)) };

  // 1. Stop loss (downside protection — never gated by cooldown).
  if (sl.enabled && pnl <= Number(sl.triggerPct)) {
    return { ...base, action: ACTION.STOP_LOSS, reason: `pnl ${(pnl * 100).toFixed(2)}% <= SL ${(sl.triggerPct * 100).toFixed(2)}%`, exitTo: sl.exitTo || 'SOL' };
  }

  // 2. Take profit.
  if (tp.enabled && pnl >= Number(tp.triggerPct)) {
    return { ...base, action: ACTION.TAKE_PROFIT, reason: `pnl ${(pnl * 100).toFixed(2)}% >= TP ${(tp.triggerPct * 100).toFixed(2)}%`, exitTo: tp.exitTo || 'SOL' };
  }

  const rebalanceReason = (() => {
    if (!ar.enabled) return null;
    const dir = pos === 'above' ? 'up' : pos === 'below' ? 'down' : null;
    const mode = ar.mode || MODE.UPDOWN;

    if (mode === MODE.SCHEDULE) {
      const due = !state.lastRebalanceMs || now - state.lastRebalanceMs >= Number(ar.scheduleMinutes || 60) * 60_000;
      return due ? { dir: 'updown', why: `fixed schedule every ${ar.scheduleMinutes || 60}m` } : null;
    }
    if (!dir) return null; // still in range: nothing to follow

    if (mode === MODE.UP && dir !== 'up') return null;
    if (mode === MODE.DOWN && dir !== 'down') return null;
    return { dir, why: `price moved ${dir} out of range` };
  })();

  if (rebalanceReason) {
    const cd = cooldownRemainingMs(state.lastRebalanceMs, ar.cooldownMinutes, now);
    const maxPerHour = Number(risk.maxRebalancesPerHour || 0);
    const overRate = maxPerHour > 0 && Number(state.rebalancesLastHour || 0) >= maxPerHour;

    if (overRate) {
      return { ...base, action: ACTION.HOLD, reason: `rebalance blocked: ${state.rebalancesLastHour} in last hour >= cap ${maxPerHour}` };
    }
    if (cd > 0) {
      return { ...base, action: ACTION.HOLD, reason: `rebalance due (${rebalanceReason.why}) but cooldown has ${Math.ceil(cd / 1000)}s left`, cooldownRemainingMs: cd };
    }
    const range = buildRange(state.activeBinId, cfg.strategy.binsBelow, cfg.strategy.binsAbove);
    return {
      ...base,
      action: ACTION.REBALANCE,
      direction: rebalanceReason.dir,
      rebalanceType: ar.type || 'swapless',
      shapeOnRebalance: ar.shapeOnRebalance || cfg.strategy.shape,
      targetRange: range,
      reason: `${rebalanceReason.why}; re-center to bins ${range.lowerBinId}..${range.upperBinId}`,
    };
  }

  // 3. Reshape Liquidity: range stays, shape re-centers around the active bin.
  if (rl.enabled && pos === 'in') {
    const center = Math.floor((state.lowerBinId + state.upperBinId) / 2);
    const drift = Math.abs(state.activeBinId - center);
    if (drift >= Number(rl.everyBins || 3)) {
      const rcd = cooldownRemainingMs(state.lastReshapeMs, rl.cooldownMinutes || 0, now);
      if (rcd > 0) {
        return { ...base, action: ACTION.HOLD, reason: `reshape due (drift ${drift} bins) but cooldown has ${Math.ceil(rcd / 1000)}s left`, cooldownRemainingMs: rcd };
      }
      return { ...base, action: ACTION.RESHAPE, driftBins: drift, shape: rl.shape || cfg.strategy.shape, reason: `active bin drifted ${drift} bins from range center (>= ${rl.everyBins || 3})` };
    }
  }

  // 4. Auto-compound: reinvest fees into the position.
  if (ac.enabled && Number(state.feeUsd || 0) >= Number(ac.minFeeUsd || 0)) {
    const ccd = cooldownRemainingMs(state.lastCompoundMs, ac.cooldownMinutes || 0, now);
    if (ccd > 0) {
      return { ...base, action: ACTION.HOLD, reason: `compound due but cooldown has ${Math.ceil(ccd / 1000)}s left`, cooldownRemainingMs: ccd };
    }
    return { ...base, action: ACTION.COMPOUND, feeUsd: Number(state.feeUsd || 0), shapeOnCompound: ac.shape || 'spot', reason: `unclaimed fees $${Number(state.feeUsd || 0).toFixed(2)} >= $${ac.minFeeUsd}` };
  }

  // 5. Auto-accumulate: claim fees out to SOL/USDC instead of compounding.
  if (aa.enabled && pos === 'in' && Number(state.feeUsd || 0) >= Number(aa.minFeeUsd || 0)) {
    return { ...base, action: ACTION.ACCUMULATE, feeUsd: Number(state.feeUsd || 0), to: aa.to || 'SOL', reason: `claim fees to ${aa.to || 'SOL'}` };
  }

  return { ...base, action: ACTION.HOLD, reason: pos === 'in' ? 'in range, nothing due' : `price ${pos} of range but mode ${ar.mode || MODE.UPDOWN} does not follow it` };
}

module.exports = { ACTION, MODE, MAX_BINS_PER_POSITION, decide, buildRange, pnlPct, equityUsd, rangePosition, cooldownRemainingMs };
