// Grade 1 is green; grades 2–5 deepen from light red to vivid crimson.
export const WARNING_GRADE_COLORS = ['#00BF80', '#FF9393', '#FF6262', '#FF3030', '#E60026']
export const HISTORY_COLOR = '#0D9494'
export const warningGradeColor = (grade: number | null | undefined) => WARNING_GRADE_COLORS[(grade ?? 1) - 1] ?? '#8A93A3'
