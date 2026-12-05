/**
 * GreatWall v0.4.3-alpha.2 探索者三类槽位管理器：
 * - `normal`（主线研究槽，上限 `maxWorkers`，Parse 0 / 运行期安排可调）；
 * - `revise_short`（按需退修短槽，按单树上限 `maxRevisePerFamily` 运行，默认每活跃学派树 +1，不挤占主线槽、无冗余全局硬锁）；
 * - `human_reserve`（总预备队保留槽，上限 `humanReserveSlots`，Parse 0 / 运行期安排可调）。
 * @module dsh-greatwall-v6up/runtime/worker_slots
 */

export function isReviseShortNode(node) {
  if (!node || typeof node !== 'object') return false
  return (
    Number(node.is_revise_leaf || 0) === 1 ||
    String(node.slot_tier || '') === 'revise_short' ||
    String(node.node_status || '').toUpperCase() === 'ACTIVE_REVISING' ||
    String(node.claimed_lead_kind || '').toUpperCase() === 'REVISE_MANUSCRIPT'
  )
}

export function isHumanPriorityNode(node) {
  if (!node || typeof node !== 'object') return false
  if (Number(node.is_human_reserve || 0) === 1) return true
  if (Object.hasOwn(node, 'operator_named')) return node.operator_named === true
  return (
    String(node.branch_kind || '').toUpperCase() === 'HUMAN_SEEDED' ||
    Boolean(Number(node.human_modified || 0) === 1) ||
    Boolean(node.resumed_after_human)
  )
}

export class WorkerSlotAllocator {
  constructor(maxWorkers = 4, humanReserveSlots = 1, maxRevisePerFamily = 1) {
    this.maxWorkers = Math.max(1, Number(maxWorkers) || 4)
    this.humanReserveSlots = Math.max(0, Number(humanReserveSlots) ?? 1)
    this.maxRevisePerFamily = Math.max(0, Number(maxRevisePerFamily) ?? 1)
    /** @type {Map<string, { priority: 'normal' | 'human_reserve' | 'revise_short', familyId: string, acquiredAt: number }>} */
    this._active = new Map()
  }

  setMaxWorkers(n) {
    this.maxWorkers = Math.max(1, Number(n) || this.maxWorkers)
  }

  setLimits({ maxWorkers = null, humanReserveSlots = null, maxRevisePerFamily = null } = {}) {
    if (Number.isFinite(Number(maxWorkers)) && Number(maxWorkers) >= 1) {
      this.maxWorkers = Math.max(1, Number(maxWorkers))
    }
    if (humanReserveSlots !== null && Number.isFinite(Number(humanReserveSlots)) && Number(humanReserveSlots) >= 0) {
      this.humanReserveSlots = Math.max(0, Number(humanReserveSlots))
    }
    if (maxRevisePerFamily !== null && Number.isFinite(Number(maxRevisePerFamily)) && Number(maxRevisePerFamily) >= 0) {
      this.maxRevisePerFamily = Math.max(0, Number(maxRevisePerFamily))
    }
  }

  get totalCapacity() {
    return this.maxWorkers + this.humanReserveSlots
  }

  get activeCount() {
    return this._active.size
  }

  get normalActiveCount() {
    let c = 0
    for (const v of this._active.values()) {
      if (v.priority === 'normal') c += 1
    }
    return c
  }

  get humanReserveActiveCount() {
    let c = 0
    for (const v of this._active.values()) {
      if (v.priority === 'human_reserve') c += 1
    }
    return c
  }

  get reviseShortActiveCount() {
    let c = 0
    for (const v of this._active.values()) {
      if (v.priority === 'revise_short') c += 1
    }
    return c
  }

  reviseShortCountInFamily(familyId) {
    const fid = String(familyId || '')
    if (!fid) return 0
    let c = 0
    for (const v of this._active.values()) {
      if (v.priority === 'revise_short' && v.familyId === fid) c += 1
    }
    return c
  }

  has(nodeId) {
    return this._active.has(nodeId)
  }

  canAcquire(node) {
    return Boolean(node?.node_id && !this.has(node.node_id) && this.availableTier(node))
  }

  availableTier(node) {
    if (isReviseShortNode(node)) {
      if (this.maxRevisePerFamily <= 0) return null
      const fid = String(node.family_id || '')
      if (fid && this.reviseShortCountInFamily(fid) >= this.maxRevisePerFamily) return null
      return 'revise_short'
    }
    if (node.slot_tier !== 'normal' && isHumanPriorityNode(node) && this.humanReserveActiveCount < this.humanReserveSlots) {
      return 'human_reserve'
    }
    return node.slot_tier !== 'human_reserve' && this.normalActiveCount < this.maxWorkers ? 'normal' : null
  }

  acquire(node) {
    if (!node?.node_id) return null
    const current = this._active.get(node.node_id)
    if (current) return current.priority
    const priority = this.availableTier(node)
    if (priority) {
      this._active.set(node.node_id, {
        priority,
        familyId: String(node.family_id || ''),
        acquiredAt: Date.now(),
      })
    }
    return priority
  }

  release(nodeId) {
    this._active.delete(nodeId)
  }

  snapshot() {
    return {
      maxWorkers: this.maxWorkers,
      humanReserveSlots: this.humanReserveSlots,
      maxRevisePerFamily: this.maxRevisePerFamily,
      activeTotal: this._active.size,
      normalActive: this.normalActiveCount,
      humanReserveActive: this.humanReserveActiveCount,
      reviseShortActive: this.reviseShortActiveCount,
      freeNormalSlots: Math.max(0, this.maxWorkers - this.normalActiveCount),
      freeHumanReserveSlots: Math.max(0, this.humanReserveSlots - this.humanReserveActiveCount),
    }
  }
}
