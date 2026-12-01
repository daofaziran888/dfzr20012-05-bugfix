<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td
            v-for="column in meta.fields"
            :key="column"
            :class="cellClass(row, column)"
            :title="cellText(row[column])"
          >
            <span v-if="column === '证据状态' && row[column] === '待补证'" class="badge badge-warn">待补证</span>
            <span v-else-if="column === '证据状态' && row[column] === '已带证据'" class="badge badge-ok">已带证据</span>
            <span v-else>{{ cellText(row[column]) }}</span>
          </td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <template v-for="action in meta.actions" :key="action">
              <button
                v-if="meta.key === 'replacement' && action === '采纳建议'"
                class="link"
                type="button"
                :data-testid="`action-${row.id}-${action}`"
                @click="openEvidence(row)"
              >
                {{ action }}
              </button>
              <button
                v-else
                class="link"
                type="button"
                :data-testid="`action-${row.id}-${action}`"
                @click="runAction(action, row)"
              >
                {{ action }}
              </button>
            </template>
            <button
              v-if="meta.key === 'replacement'"
              class="link"
              type="button"
              :data-testid="`evidence-${row.id}`"
              @click="openEvidence(row)"
            >
              条款证据
            </button>
            <button
              v-if="meta.key === 'approval'"
              class="link"
              type="button"
              :data-testid="`verify-${row.id}`"
              @click="openVerification(row)"
            >
              证据复核
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="requiredFields.includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 采纳前选择条款证据单：送审范围按所选证据冻结 -->
    <div v-if="showEvidence" class="modal-backdrop" data-testid="evidence-modal">
      <form class="modal modal-wide" @submit.prevent="confirmAdopt">
        <h3>选择条款证据单 — {{ evidenceContext?.replacement_code }}</h3>
        <p class="modal-tip">
          合同「{{ evidenceContext?.contract_name || '未关联合同' }}」；采纳后审批送审范围按所选证据的版本、位置与原句冻结。
        </p>
        <p v-if="!evidenceCandidates.length" class="error-text">
          该建议缺少条款证据单，需先补证（补录出处与原句）后才能采纳送审；系统不会自动套用同名合同的摘录。
        </p>
        <label
          v-for="candidate in evidenceCandidates"
          :key="candidate.evidence_id"
          class="evidence-card"
          :class="{ selected: selectedEvidenceId === candidate.evidence_id }"
        >
          <input
            v-model="selectedEvidenceId"
            type="radio"
            name="evidence"
            :value="candidate.evidence_id"
            :data-testid="`evidence-option-${candidate.evidence_id}`"
          />
          <div class="evidence-body">
            <div class="evidence-head">
              <strong>{{ candidate.position }}</strong>
              <span class="evidence-meta">{{ candidate.rule_id }} · {{ candidate.rule_name }} · {{ candidate.risk_level }}</span>
            </div>
            <p class="evidence-text">原句：{{ candidate.original_text }}</p>
            <p class="evidence-meta">
              正文版本：{{ candidate.text_version || '未标注' }} ｜ 指纹：{{ candidate.text_fingerprint }}
            </p>
          </div>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showEvidence = false">取消</button>
          <button
            class="btn primary"
            data-testid="confirm-evidence"
            type="submit"
            :disabled="creating || !selectedEvidenceId"
          >
            {{ creating ? '提交中…' : '按所选证据采纳并送审' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 审批侧证据复核：对照同合同最新扫描，区分一致/已改版/需补证 -->
    <div v-if="showVerification" class="modal-backdrop" data-testid="verification-modal">
      <div class="modal modal-wide">
        <h3>条款证据复核 — {{ verification?.approval_id }}</h3>
        <template v-if="verification">
          <p :class="['verification-result', `verification-${verification.verification}`]">
            {{ verificationLabel(verification.verification) }}
          </p>
          <p class="modal-tip">{{ verification.message }}</p>
          <dl class="verify-grid">
            <dt>送审合同</dt><dd>{{ verification.contract_name || '—' }}</dd>
            <dt>条款位置</dt><dd>{{ verification.position || '—' }}</dd>
            <dt>采纳扫描 / 版本</dt>
            <dd>scan-{{ verification.adopted_scan_id ?? '—' }} ｜ {{ verification.adopted_text_version || '未标注' }}</dd>
            <dt>最新扫描 / 版本</dt>
            <dd>scan-{{ verification.latest_scan_id ?? '—' }} ｜ {{ verification.latest_text_version || '未标注' }}</dd>
            <dt>采纳时原句</dt><dd>{{ verification.adopted_text || '（历史记录缺少原句，需补证）' }}</dd>
            <dt>最新扫描原句</dt><dd>{{ verification.latest_text || '—' }}</dd>
            <dt>改写方案</dt><dd>{{ verification.revision_text || '—' }}</dd>
            <dt>指纹比对</dt>
            <dd>{{ verification.adopted_fingerprint || '—' }} → {{ verification.latest_fingerprint || '—' }}</dd>
          </dl>
        </template>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="showVerification = false">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  fetchReplacementEvidence,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  verifyApprovalEvidence,
} from '@/api/backend-service'
import type {
  ActionResult,
  ClauseEvidence,
  EntryRow,
  EntryValue,
  EvidenceVerification,
  EvidenceVerificationStatus,
  ReplacementEvidenceResponse,
} from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const requiredFields = meta.requiredFields ?? meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const showEvidence = ref(false)
const evidenceContext = ref<ReplacementEvidenceResponse | null>(null)
const evidenceCandidates = ref<ClauseEvidence[]>([])
const selectedEvidenceId = ref('')
const pendingAdoptRow = ref<EntryRow | null>(null)

const showVerification = ref(false)
const verification = ref<EvidenceVerification | null>(null)

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function cellText(value: EntryValue): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return '—'
  return String(value)
}

function cellClass(row: EntryRow, column: string): Record<string, boolean> {
  return {
    'cell-wrap': column === '原文摘录' || column === '备注说明' || column === '修正方案',
    'cell-need-evidence': column === '证据状态' && row[column] === '待补证',
  }
}

function verificationLabel(status: EvidenceVerificationStatus): string {
  const labels: Record<EvidenceVerificationStatus, string> = {
    consistent: '证据一致：该条款原文与采纳时扫描相同',
    revised: '合同已改版：最新扫描原句发生变化，历史送审证据保持不变',
    removed: '条款已移除：最新扫描找不到该位置，需人工确认',
    needs_evidence: '需要补证：历史记录缺少条款证据单，不能自动套用同名合同摘录',
  }
  return labels[status]
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function openEvidence(row: EntryRow) {
  errorMessage.value = ''
  try {
    const context = await fetchReplacementEvidence(Number(row.id))
    evidenceContext.value = context
    evidenceCandidates.value = context.candidates
    selectedEvidenceId.value = context.own_evidence_id || (context.candidates.length === 1 ? context.candidates[0].evidence_id : '')
    pendingAdoptRow.value = row
    showEvidence.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '条款证据单读取失败'
  }
}

async function confirmAdopt() {
  if (!pendingAdoptRow.value || !selectedEvidenceId.value) return
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await applyAction(
      meta.key,
      Number(pendingAdoptRow.value.id),
      '采纳建议',
      selectedEvidenceId.value,
    )
    if (!result.ok) throw new Error(result.message)
    showEvidence.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '采纳失败'
  } finally {
    creating.value = false
  }
}

async function openVerification(row: EntryRow) {
  errorMessage.value = ''
  verification.value = null
  try {
    verification.value = await verifyApprovalEvidence(Number(row.id))
    showVerification.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '证据复核失败'
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    let result: ActionResult
    if (meta.key === 'replacement' && action === '采纳建议') {
      // 采纳必须先选定条款证据单，由证据单确定送审的版本、位置与原句
      await openEvidence(row)
      return
    } else {
      result = await applyAction(meta.key, Number(row.id), action)
    }
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
