var mayordomoApp = angular.module("mayordomo-app", []);

mayordomoApp.controller("MayordomoController", function ($http, $scope) {
    $scope.devices = {};

    // Inicialización de Gráficas
    var chartCaldera = new Highcharts.Chart(calderaChartOptions);
    var chartCalefaccionJordi = new Highcharts.Chart(calefaccionJordiOptions);
    var chartCalefaccionPapa = new Highcharts.Chart(calefaccionPapaOptions);
    var chartCalefaccionNuri = new Highcharts.Chart(calefaccionNuriOptions);

    getDevices();

    function getDevices() {
        $http.get("http://mayordomo.bramez.com:8080/devices").success(function (data, status, headers, config) {

            // --- ACTUALIZACIÓN INTELIGENTE DE GRÁFICAS ---
            var tempACS = data['acs'] ? data['acs'].temperature : null;
            var tempJordi = data['jordi'] ? data['jordi'].temperature : null;
            var tempPapa = data['papa'] ? data['papa'].temperature : null;
            var tempNuri = data['nuri'] ? data['nuri'].temperature : null;

            // Función Helper: Maneja el estado NULL vs VALIDO
            function updateChart(chart, val) {
                var point = chart.series[0].points[0];
                var minVal = chart.yAxis[0].min;

                if (val !== null && val !== undefined) {
                    // CASO 1: Tenemos temperatura
                    point.update({
                        y: val,
                        dataLabels: {
                            format: '{y:.1f}' // Muestra el número con 1 decimal
                        }
                    });
                } else {
                    // CASO 2: NO tenemos temperatura (Error o apagado)
                    point.update({
                        y: minVal, // Llevamos la aguja al mínimo (15 o 10) para que no moleste
                        dataLabels: {
                            format: '?' // Cambiamos el texto de la caja roja por ?
                        }
                    });
                }
            }

            // Actualizamos cada gráfica usando la lógica nueva
            updateChart(chartCaldera, tempACS);
            updateChart(chartCalefaccionJordi, tempJordi);
            updateChart(chartCalefaccionPapa, tempPapa);
            updateChart(chartCalefaccionNuri, tempNuri);


            // --- ACTUALIZACIÓN DE DATOS PARA HTML ---
            // Esto es para que en el resto de la web (fuera de las gráficas) también salga "?"
            angular.forEach(data, function(device, key) {
                if (device.temperature === null || device.temperature === undefined) {
                    device.temperature = "?";
                }
            });

            $scope.devices = data;
        });
    }

    setInterval(getDevices, 10000);

    function setColorCaldera(color) {
        if(chartCaldera.yAxis && chartCaldera.yAxis[0]) {
            chartCaldera.yAxis[0].plotLinesAndBands[3].svgElem.attr({ fill: color });
        }
    }

    $scope.toggleDevice = function (name, device) {
        device['soft_status'] = !device['soft_status'];
        $http.put("http://mayordomo.bramez.com:8080/devices/" + name + "/rele", device)
            .success(function (result) { getDevices(); })
            .error(function () {
                device['soft_status'] = !device['soft_status'];
                console.error("Error toggling device " + name);
            });
    }
});