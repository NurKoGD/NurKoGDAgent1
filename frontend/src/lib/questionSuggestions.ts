import type { Schema } from './api'
import { classifyColumnType, type PreviewColumnType } from './dataPreview.ts'

const MAX_SUGGESTIONS = 4

interface ColumnInfo {
  name: string
  type: PreviewColumnType
  dateLike: boolean
  idLike: boolean
}

function normalizeName(name: string): string {
  return name.trim().toLowerCase()
}

function isDateLike(name: string, type: PreviewColumnType): boolean {
  if (type === 'date') return true
  return /日期|时间|年月|月份|季度|周次|年份|date|datetime|time|month|year|quarter|week/i.test(name)
}

function isIdLike(name: string): boolean {
  return /(^|[_\-\s])id$|编号|编码|序号|流水号|订单号|学号|工号|身份证|uuid/i.test(name)
}

function columnInfos(schema?: Schema | null): ColumnInfo[] {
  const columns = Array.isArray(schema?.columns) ? schema.columns : []
  return columns
    .map((rawName) => String(rawName ?? '').trim())
    .filter(Boolean)
    .map((name) => {
      const type = classifyColumnType(schema?.dtypes?.[name])
      return {
        name,
        type,
        dateLike: isDateLike(name, type),
        idLike: isIdLike(normalizeName(name)),
      }
    })
}

function addUnique(target: string[], question: string): void {
  if (question && !target.includes(question)) target.push(question)
}

export function buildQuestionSuggestions(schema?: Schema | null): string[] {
  const infos = columnInfos(schema)
  const dates = infos.filter((column) => column.dateLike)
  const metrics = infos.filter((column) => column.type === 'numeric' && !column.idLike)
  const categories = infos.filter(
    (column) => (column.type === 'text' || column.type === 'other') && !column.idLike && !column.dateLike,
  )
  const questions: string[] = []
  const date = dates[0]?.name
  const category = categories[0]?.name
  const metric = metrics[0]?.name

  if (date && metric) {
    addUnique(questions, `按「${date}」统计「${metric}」的总量，哪个时间段最高？`)
  }

  if (category && metric) {
    addUnique(questions, `按「${category}」汇总「${metric}」，哪一类最高？`)
  }

  if (date && metric) {
    addUnique(questions, `请用折线图展示「${date}」与「${metric}」的变化趋势。`)
  }

  if (category && metric) {
    addUnique(questions, `请用柱状图展示各「${category}」的「${metric}」对比。`)
  }

  if (metrics.length >= 2) {
    addUnique(questions, `「${metrics[0].name}」和「${metrics[1].name}」的平均值分别是多少？`)
  } else if (metric) {
    addUnique(questions, `「${metric}」的平均值、最大值和最小值分别是多少？`)
  }

  if (date && !metric) {
    addUnique(questions, `按「${date}」统计记录数量，变化趋势如何？`)
  }

  if (category && !metric) {
    addUnique(questions, `「${category}」有哪些不同取值？各自有多少条记录？`)
  }

  addUnique(questions, '哪些列存在缺失值？')
  addUnique(questions, '这份数据有多少行多少列？')

  return questions.slice(0, MAX_SUGGESTIONS)
}
