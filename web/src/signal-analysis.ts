export function movingAverage(values: number[], window: number): number[] {
  const scale = Math.max(...values.map(Math.abs)) || 1
  let total = 0
  return values.map((value, index) => {
    if (index >= window) total -= values[index - window] / scale
    total += value / scale
    const mean = total / Math.min(index + 1, window)
    return Math.max(-1, Math.min(1, mean)) * scale
  })
}

export function linearFit(values: number[]) {
  const scale = Math.max(...values.map(Math.abs)) || 1
  const middle = (values.length - 1) / 2
  const mean = values.reduce((sum, value) => sum + value / scale, 0) / values.length
  let cross = 0
  let spreadX = 0
  let spreadY = 0
  values.forEach((value, index) => {
    const dx = index - middle
    const dy = value / scale - mean
    cross += dx * dy
    spreadX += dx * dx
    spreadY += dy * dy
  })
  const slope = spreadX ? cross / spreadX : 0
  return {
    slope: slope * scale,
    rSquared: spreadY && spreadX ? Math.min(1, cross * cross / (spreadX * spreadY)) : null,
    fitted: values.map((_, index) => (mean + (index - middle) * slope) * scale),
  }
}

// Zero-padding changes the frequency grid. Amplitudes use the original sample count.
export function spectrum(values: number[]) {
  let size = 1
  while (size < values.length) size *= 2
  const real = new Float64Array(size)
  const imaginary = new Float64Array(size)
  const scale = Math.max(...values.map(Math.abs)) || 1
  for (let i = 0, reversed = 0; i < size; i++) {
    real[reversed] = (values[i] ?? 0) / scale
    let bit = size >> 1
    while (bit > 0 && (reversed & bit)) {
      reversed ^= bit
      bit >>= 1
    }
    reversed ^= bit
  }
  for (let width = 2; width <= size; width *= 2) {
    for (let offset = 0; offset < width / 2; offset++) {
      const angle = -2 * Math.PI * offset / width
      const cosine = Math.cos(angle)
      const sine = Math.sin(angle)
      for (let i = offset; i < size; i += width) {
        const other = i + width / 2
        const re = cosine * real[other] - sine * imaginary[other]
        const im = sine * real[other] + cosine * imaginary[other]
        real[other] = real[i] - re
        imaginary[other] = imaginary[i] - im
        real[i] += re
        imaginary[i] += im
      }
    }
  }
  return Array.from({length: Math.floor(size / 2) + 1}, (_, i) =>
    Math.hypot(real[i], imaginary[i]) / values.length * (i === 0 || i === size / 2 ? 1 : 2) * scale)
}
