// ==========================================
// 1. ESTILOS COMUNES (Constantes)
// ==========================================

var commonDataLabelStyle = {
    enabled: true,
    y: 25,
    borderWidth: 0,
    backgroundColor: '#ff3333',
    borderRadius: 3,
    color: '#FFFFFF',
    style: { fontSize: '14px', fontWeight: 'bold', textShadow: 'none' },
    format: '{y:.1f}'
};

var commonGaugeOptions = {
    gauge: {
        dial: {
            radius: '90%', backgroundColor: 'black', borderColor: 'black', borderWidth: 1,
            baseWidth: 5, topWidth: 1, baseLength: '0%', rearLength: '0%'
        },
        pivot: { radius: 5, backgroundColor: 'black' }
    }
};

// El bloque "pane" es idéntico en todos, lo sacamos fuera
var commonPane = {
    startAngle: -150, endAngle: 150,
    background: [{
        backgroundColor: { linearGradient: {x1: 0, y1: 0, x2: 0, y2: 1}, stops: [[0, '#FFF'], [1, '#333']] },
        borderWidth: 0, outerRadius: '109%'
    }, {
        backgroundColor: { linearGradient: {x1: 0, y1: 0, x2: 0, y2: 1}, stops: [[0, '#333'], [1, '#FFF']] },
        borderWidth: 1, outerRadius: '107%'
    }, {
        // default background
    }, {
        backgroundColor: '#DDD', borderWidth: 0, outerRadius: '105%', innerRadius: '103%'
    }]
};

// Estilo visual del Eje Y (sin rangos)
var commonYAxisStyle = {
    minorTickInterval: 'auto', minorTickWidth: 1, minorTickLength: 10, minorTickPosition: 'inside', minorTickColor: '#666',
    tickPixelInterval: 30, tickWidth: 2, tickPosition: 'inside', tickLength: 10, tickColor: '#666',
    labels: { step: 2, rotation: 'auto' },
    title: { text: 'ºC' }
};

// ==========================================
// 2. DEFINICIÓN DE BANDAS DE COLOR
// ==========================================

// Bandas para la Caldera (ACS)
var bandsACS = [
    { from: 10, to: 40, color: '#66d2ff' }, // Blue
    { from: 40, to: 50, color: '#ffb966' }, // Yellow
    { from: 50, to: 60, color: '#ff9416' }, // Orange
    { from: 60, to: 80, color: '#ff4800' }  // Red
];

// Bandas para las Calefacciones (Jordi, Papa, Nuri son iguales)
var bandsCalefaccion = [
    { from: 10, to: 18, color: '#66d2ff' },
    { from: 18, to: 20, color: '#ffb966' },
    { from: 20, to: 22, color: '#ff9416' },
    { from: 22, to: 25, color: '#ff4800' }
];

// ==========================================
// 3. FUNCIÓN GENERADORA (LA FÁBRICA)
// ==========================================

function createGaugeConfig(renderId, title, min, max, bands) {
    return {
        chart: {
            renderTo: renderId,
            type: 'gauge',
            plotBackgroundColor: null, plotBackgroundImage: null, plotBorderWidth: 0, plotShadow: false
        },
        title: { text: title },
        tooltip: { enabled: false },
        pane: commonPane,           // Reutilizamos el pane gigante
        plotOptions: commonGaugeOptions, // Reutilizamos estilo de aguja
        yAxis: angular.extend({}, commonYAxisStyle, { // Mezclamos estilo común con rangos específicos
            min: min,
            max: max,
            plotBands: bands
        }),
        series: [{
            name: 'Temperatura',
            data: [min], // Inicializamos en el mínimo para que no salte
            dataLabels: commonDataLabelStyle
        }]
    };
}

// ==========================================
// 4. CREACIÓN DE LAS OPCIONES FINALES
// ==========================================

var calderaChartOptions     = createGaugeConfig('container-caldera', 'Agua caliente', 10, 80, bandsACS);
var calefaccionJordiOptions = createGaugeConfig('container-jordi',   'jordi',         15, 25, bandsCalefaccion);
var calefaccionPapaOptions  = createGaugeConfig('container-papa',    'papa',          15, 25, bandsCalefaccion);
var calefaccionNuriOptions  = createGaugeConfig('container-nuri',    'nuri',          15, 25, bandsCalefaccion);


